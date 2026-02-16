# import uuid
# from sqlalchemy.orm import Session
# from . import models, schemas

# def create_job(db: Session, input_pdf_url: str) -> models.Job:
#     db_job = models.Job(id=uuid.uuid4(), input_pdf_url=input_pdf_url)
#     db.add(db_job)
#     db.commit()
#     db.refresh(db_job)
#     return db_job

# def get_job(db: Session, job_id: uuid.UUID) -> models.Job | None:
#     return db.query(models.Job).filter(models.Job.id == job_id).first()

# def get_all_jobs(db: Session, skip: int = 0, limit: int = 100):
#     return db.query(models.Job).order_by(models.Job.created_at.desc()).offset(skip).limit(limit).all()

# def update_job_status(db: Session, job_id: uuid.UUID, status: models.JobStatus):
#     db_job = get_job(db, job_id)
#     if db_job:
#         db_job.status = status
#         db.commit()
#         db.refresh(db_job)
#     return db_job

# def set_job_completed(db: Session, job_id: uuid.UUID, csv_url: str, images_prefix: str):
#     db_job = get_job(db, job_id)
#     if db_job:
#         db_job.status = models.JobStatus.COMPLETED
#         db_job.output_csv_url = csv_url
#         db_job.output_images_prefix = images_prefix
#         db.commit()
#         db.refresh(db_job)
#     return db_job

import uuid
from sqlalchemy.orm import Session
from . import models, schemas
import logging

logger = logging.getLogger(__name__)

def create_job_placeholder(db: Session) -> models.Job:
    """Creates a job record with only a UUID to reserve it."""
    db_job = models.Job(id=uuid.uuid4(), input_pdf_url="pending_upload")
    db.add(db_job)
    db.commit()
    db.refresh(db_job)
    return db_job

def update_job_input_url(db: Session, job_id: uuid.UUID, input_pdf_url: str) -> models.Job:
    """Updates a job record with its final input PDF URL."""
    db_job = get_job(db, job_id)
    if db_job:
        db_job.input_pdf_url = input_pdf_url
        db.commit()
        db.refresh(db_job)
    return db_job

def delete_job(db: Session, job_id: uuid.UUID):
    """Deletes a job record, used if the initial upload fails."""
    db_job = get_job(db, job_id)
    if db_job:
        db.delete(db_job)
        db.commit()


def get_job(db: Session, job_id: uuid.UUID) -> models.Job | None:
    return db.query(models.Job).filter(models.Job.id == job_id).first()

def get_all_jobs(db: Session, skip: int = 0, limit: int = 100):
    return db.query(models.Job).order_by(models.Job.created_at.desc()).offset(skip).limit(limit).all()

def update_job_status(db: Session, job_id: uuid.UUID, status: models.JobStatus):
    db_job = get_job(db, job_id)
    if db_job:
        db_job.status = status
        db.commit()
        db.refresh(db_job)
    return db_job


def set_job_completed(db: Session, job_id: uuid.UUID, csv_url: str, images_prefix: str):
    """
    Sets the job to completed and stores the final output URLs/prefixes.
    The images_prefix is now the S3 "folder" path for the cropped images.
    """
    db_job = get_job(db, job_id)
    if db_job:
        db_job.status = models.JobStatus.COMPLETED
        db_job.output_csv_url = csv_url
        db_job.output_images_prefix = images_prefix 
        db.commit()
        db.refresh(db_job)
    return db_job

def create_product_data_records(db: Session, job_id: uuid.UUID, product_list: list):
    """
    Creates multiple ProductData records in the database from a list of products.
    """
    new_products = []
    for item in product_list:
        # Create a new ProductData object for each item in the list
        db_product = models.ProductData(
            job_id=job_id,
            product_name=item.get("product_name", "N/A"),
            cropped_image_url=item.get("cropped_image_s3_url"), # We'll get this from stage 1
            pim_matched_category=item.get("pim_matched_category"),
            ai_short_description=item.get("ai_short_description"),
            price=item.get("price_details_str"),
            discount=item.get("discount_str"),
            global_details=item.get("global_details"),
            inferred_key_attributes=item.get("inferred_key_attributes_str"),
            general_explicit_attributes=item.get("general_explicit_attributes_str"),
            advanced_visual_attributes=item.get("advanced_visual_attributes_str"),
            source_pdf=item.get("source_pdf"),
            page_number=str(item.get("page_number")),
            bounding_box=item.get("bounding_box_str"),
        )
        new_products.append(db_product)
    
    # Add all new product objects to the session at once
    db.add_all(new_products)
    # Commit the changes to the database
    db.commit()
    logger.info(f"Successfully saved {len(new_products)} product records to the database for job {job_id}.")
