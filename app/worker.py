# import logging
# import boto3
# from botocore.exceptions import NoCredentialsError
# from pathlib import Path
# import tempfile
# import shutil
# from sqlalchemy.orm import Session
# from . import crud, models, config

# # Import your refactored pipeline functions
# from pipeline_scripts import (
#     part_1,
#     part_2a, 
#     part_2b, 
#     part_3, 
#     part_4,
#     part_5_create_csv
# )

# from pipeline_scripts.part_3 import (
#     format_price_details,
#     calculate_discount,
#     format_bounding_box,
#     format_attributes
# )


# logging.basicConfig(level=logging.INFO)
# logger = logging.getLogger(__name__)

# settings = config.settings
# # print(settings.AWS_ACCESS_KEY_ID)
# s3_client = boto3.client(
#     "s3",
    
#     region_name=settings.AWS_REGION,
# )

# def run_the_pipeline(job_id: str, db: Session):
#     logger.info(f"Starting pipeline for job_id: {job_id}")
#     job = crud.get_job(db, job_id)
#     if not job:
#         logger.error(f"Job {job_id} not found in DB."); return

#     crud.update_job_status(db, job_id, models.JobStatus.IN_PROGRESS)

#     with tempfile.TemporaryDirectory() as temp_dir:
#         temp_path = Path(temp_dir)
#         try:
#             # --- NEW: Define structured S3 keys from the job_id ---
#             job_id_str = str(job.id)
#             # The key to the input PDF in S3
#             input_s3_key = f"attribute_extractor/{job_id_str}/input/{job.input_pdf_url.split('/')[-1]}"
#             # The prefix (folder) for all output
#             output_s3_prefix = f"attribute_extractor/{job_id_str}/output"
#             # The specific prefix for cropped images
#             cropped_images_s3_prefix = f"{output_s3_prefix}/cropped_images"
            
#             # Download the input file from S3
#             local_pdf_path = temp_path / input_s3_key.split('/')[-1]
#             logger.info(f"Downloading s3://{settings.S3_BUCKET_INPUT}/{input_s3_key} to {local_pdf_path}")
#             s3_client.download_file(settings.S3_BUCKET_INPUT, input_s3_key, str(local_pdf_path))

#             # --- Execute Pipeline Stages In-Memory ---
#             logger.info("--- RUNNING STAGE 1 (Detect & Upload Crops) ---")
#             metadata_s1, cropped_images_s3_prefix = part_1.run_stage_1(...)
            
#             logger.info("--- RUNNING STAGE 2a (Generate Path) ---")
#             metadata_s2a = part_2a.run_stage_2a(...)

#             logger.info("--- RUNNING STAGE 2b (Map Taxonomy) ---")
#             metadata_s2b = part_2b.run_stage_2b(...)

#             logger.info("--- RUNNING STAGE 3 (Image-Based Enrichment) ---")
#             metadata_s3 = part_3.run_stage_3(
#                 input_metadata_list=metadata_s2b,
#                 s3_client=s3_client,
#                 s3_bucket=settings.S3_BUCKET_OUTPUT
#             )

#             logger.info("--- RUNNING STAGE 4 (Global Web Enrichment) ---")
#             metadata_s4 = part_4.run_stage_4(
#                 input_metadata_list=metadata_s3
#             )

#             # --- PRE-PROCESSING FOR FINAL CSV ---
#             # The CSV stage expects simple strings, not complex objects.
#             # We format the data here before passing it to the CSV creator.
#             logger.info("--- Pre-processing data for final CSV export ---")
#             for item in metadata_s4:
#                 item['price_details_str'] = format_price_details(item.get("price_details", {}))
#                 item['discount_str'] = calculate_discount(item.get("price_details", {}))
#                 item['bounding_box_str'] = format_bounding_box(item.get("bounding_box", []))
#                 item['inferred_key_attributes_str'] = format_attributes(item.get("inferred_key_attributes", []))
#                 item['general_explicit_attributes_str'] = format_attributes(item.get("general_explicit_attributes", []))
#                 item['advanced_visual_attributes_str'] = format_attributes(item.get("advanced_visual_attributes", []))


#             logger.info("--- RUNNING STAGE 5 (Create and Upload Final CSV) ---")
#             final_csv_url = part_5_create_csv.create_and_upload_final_csv(
#                 final_metadata_list=metadata_s4,
#                 s3_client=s3_client,
#                 s3_bucket=settings.S3_BUCKET_OUTPUT,
#                 s3_output_prefix=output_s3_prefix
#             )

#             # --- Update job status to COMPLETED ---
#             crud.set_job_completed(db, job.id, final_csv_url, cropped_images_s3_prefix)
#             logger.info(f"Job {job.id} COMPLETED successfully.")

#         except Exception as e:
#             logger.error(f"Pipeline for job {job.id} FAILED. Error: {e}", exc_info=True)
#             crud.update_job_status(db, job.id, models.JobStatus.FAILED)

import logging
import boto3
from botocore.exceptions import NoCredentialsError
from pathlib import Path
import tempfile
import shutil
from sqlalchemy.orm import Session
from . import crud, models, config

from pipeline_scripts import (
    part_1,
    part_2a, 
    part_2b, 
    part_3, 
    part_4,
    part_5_create_csv
)

from pipeline_scripts.part_3 import (
    format_price_details,
    calculate_discount,
    format_bounding_box,
    format_attributes
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

settings = config.settings

s3_client = boto3.client(
    "s3",
    region_name=settings.AWS_REGION,
)

def run_the_pipeline(job_id: str, db: Session):
    logger.info(f"Starting pipeline for job_id: {job_id}")
    job = crud.get_job(db, job_id)
    if not job:
        logger.error(f"Job {job_id} not found in DB."); return

    crud.update_job_status(db, job_id, models.JobStatus.IN_PROGRESS)

    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        try:
            job_id_str = str(job.id)
            input_s3_key = f"attribute_extractor/{job_id_str}/input/{job.input_pdf_url.split('/')[-1]}"
            output_s3_prefix = f"attribute_extractor/{job_id_str}/output"
            cropped_images_s3_prefix = f"{output_s3_prefix}/cropped_images"
            
            # Download the input file from S3
            local_pdf_path = temp_path / input_s3_key.split('/')[-1]
            logger.info(f"Downloading s3://{settings.S3_BUCKET_INPUT}/{input_s3_key} to {local_pdf_path}")
            s3_client.download_file(settings.S3_BUCKET_INPUT, input_s3_key, str(local_pdf_path))

            # --- Execute Pipeline Stages In-Memory ---
            logger.info("--- RUNNING STAGE 1 (Detect & Upload Crops) ---")
            page_images_dir = temp_path / "page_images"
            page_images_dir.mkdir()
            
            metadata_s1, _ = part_1.run_stage_1(
                input_pdf_path=local_pdf_path,
                temp_page_images_dir=page_images_dir,
                s3_client=s3_client,
                s3_bucket=settings.S3_BUCKET_OUTPUT,
                s3_prefix_for_crops=cropped_images_s3_prefix,
                yolo_model_path="models/best.pt"
            )
            
            logger.info("--- RUNNING STAGE 2a (Generate Path) ---")
            metadata_s2a = part_2a.run_stage_2a(
                input_metadata_list=metadata_s1,
                s3_client=s3_client,
                s3_bucket=settings.S3_BUCKET_OUTPUT
            )

            logger.info("--- RUNNING STAGE 2b (Map Taxonomy) ---")
            metadata_s2b = part_2b.run_stage_2b(
                input_metadata_list=metadata_s2a,
                pim_taxonomy_path=Path("taxonomy/pim_taxonomy.csv")
            )

            logger.info("--- RUNNING STAGE 3 (Image-Based Enrichment) ---")
            metadata_s3 = part_3.run_stage_3(
                input_metadata_list=metadata_s2b,
                s3_client=s3_client,
                s3_bucket=settings.S3_BUCKET_OUTPUT
            )

            logger.info("--- RUNNING STAGE 4 (Global Web Enrichment) ---")
            metadata_s4 = part_4.run_stage_4(
                input_metadata_list=metadata_s3
            )

            # --- PRE-PROCESSING FOR FINAL CSV ---
            logger.info("--- Pre-processing data for final CSV export ---")
            for item in metadata_s4:
                item['price_details_str'] = format_price_details(item.get("price_details", {}))
                item['discount_str'] = calculate_discount(item.get("price_details", {}))
                item['bounding_box_str'] = format_bounding_box(item.get("bounding_box", []))
                item['inferred_key_attributes_str'] = format_attributes(item.get("inferred_key_attributes", []))
                item['general_explicit_attributes_str'] = format_attributes(item.get("general_explicit_attributes", []))
                item['advanced_visual_attributes_str'] = format_attributes(item.get("advanced_visual_attributes", []))

            logger.info("--- RUNNING STAGE 5 (Create and Upload Final CSV) ---")
            final_csv_url = part_5_create_csv.create_and_upload_final_csv(
                final_metadata_list=metadata_s4,
                s3_client=s3_client,
                s3_bucket=settings.S3_BUCKET_OUTPUT,
                s3_output_prefix=output_s3_prefix
            )
            
            logger.info(f"--- Saving structured product data to database for job {job.id} ---")
            crud.create_product_data_records(db=db, job_id=job.id, product_list=metadata_s4)

            crud.set_job_completed(db, job.id, final_csv_url, cropped_images_s3_prefix)
            logger.info(f"Job {job.id} COMPLETED successfully.")

        except Exception as e:
            logger.error(f"Pipeline for job {job.id} FAILED. Error: {e}", exc_info=True)
            crud.update_job_status(db, job.id, models.JobStatus.FAILED)