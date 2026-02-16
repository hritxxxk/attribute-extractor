import uuid
from fastapi import FastAPI, File, UploadFile, Depends, HTTPException
from sqlalchemy.orm import Session
import boto3
from botocore.exceptions import NoCredentialsError
from fastapi.staticfiles import StaticFiles


from celery_worker import celery_app

from . import crud, models, schemas, config, worker
from .database import SessionLocal, engine, get_db, Base


Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="E-commerce Data Pipeline API",
    description="API for uploading PDFs and processing them to extract product data.",
    version="1.0.0"
)

settings = config.settings

# Initialize the S3 client using credentials from settings
s3_client = boto3.client(
    "s3",
    region_name=settings.AWS_REGION,
)


@celery_app.task(name="run_pipeline_task", bind=True)
def run_pipeline_task(self, job_id: str):
    """
    Celery task wrapper for the main pipeline logic.
    The `bind=True` argument makes `self` available, which allows for tracking task state.
    
    Args:
        job_id (str): The UUID of the job to process, passed as a string.
    """
    db: Session = SessionLocal()
    try:
        
        worker.run_the_pipeline(job_id, db)
    except Exception as exc:
        
        print(f"Task {self.request.id} failed: {exc}")
        # Update the job status in the database to FAILED
        crud.update_job_status(db, job_id, models.JobStatus.FAILED)
        raise
    finally:
        db.close()


# --- API Endpoints ---

@app.post("/upload/", response_model=schemas.JobBase, status_code=202)
def upload_pdf_and_create_job(
    file: UploadFile = File(..., description="The PDF file to be processed."),
    db: Session = Depends(get_db)
):
    """
    Accepts a PDF file upload, saves it to S3, creates a job record in the database,
    and dispatches a task to the Celery queue for background processing.

    This endpoint returns immediately with a 'PENDING' job status. The client should
    then poll the `/jobs/{job_id}` endpoint to check for completion.
    """
    if not file.filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Invalid file type. Only PDF is accepted.")

    temp_job = crud.create_job_placeholder(db=db)
    job_id_str = str(temp_job.id)

    s3_key = f"attribute_extractor/{job_id_str}/input/{file.filename}"

    try:
        s3_client.upload_fileobj(file.file, settings.S3_BUCKET_INPUT, s3_key)
        input_pdf_url = f"https://{settings.S3_BUCKET_INPUT}.s3.{settings.AWS_REGION}.amazonaws.com/{s3_key}"
    except NoCredentialsError:
        crud.delete_job(db, temp_job.id)
        raise HTTPException(status_code=500, detail="Could not authenticate with S3.")
    except Exception as e:
        crud.delete_job(db, temp_job.id)
        raise HTTPException(status_code=500, detail=f"Failed to upload to S3: {str(e)}")

    job = crud.update_job_input_url(db, job_id=temp_job.id, input_pdf_url=input_pdf_url)
    
    run_pipeline_task.delay(job_id_str)
    
    return job

@app.get("/jobs/", response_model=list[schemas.JobBase])
def get_all_jobs(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    """
    Retrieve a list of all jobs, sorted by creation date.
    Supports pagination with 'skip' and 'limit' query parameters.
    """
    jobs = crud.get_all_jobs(db, skip=skip, limit=limit)
    return jobs

@app.get("/jobs/{job_id}", response_model=schemas.JobDetails)
def get_job_details(job_id: uuid.UUID, db: Session = Depends(get_db)):
    """
    Retrieve the detailed status and results of a specific job by its ID.
    This is the endpoint the frontend should poll to check for task completion.
    """
    job = crud.get_job(db, job_id=job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    response_data = schemas.JobDetails.from_orm(job)

    if job.status == models.JobStatus.COMPLETED and job.output_images_prefix:
        image_urls = []
        try:
            paginator = s3_client.get_paginator('list_objects_v2')
            pages = paginator.paginate(Bucket=settings.S3_BUCKET_OUTPUT, Prefix=job.output_images_prefix)
            for page in pages:
                for obj in page.get('Contents', []):
                    key = obj['Key']
                    url = f"https://{settings.S3_BUCKET_OUTPUT}.s3.{settings.AWS_REGION}.amazonaws.com/{key}"
                    image_urls.append(url)
            response_data.output_image_urls = image_urls
        except Exception as e:
           
            print(f"Could not list S3 images for job {job_id}: {e}")

    return response_data