import json
import io
from pathlib import Path
import fitz  # PyMuPDF
from PIL import Image as PIL_Image
from ultralytics import YOLO
import logging
import boto3

logger = logging.getLogger(__name__)

def run_stage_1(
    input_pdf_path: Path,
    temp_page_images_dir: Path,
    s3_client: boto3.client,
    s3_bucket: str,
    s3_prefix_for_crops: str,  
    yolo_model_path: str,
) -> tuple[list, str]:
    """
    Detects products, crops them, uploads crops to S3 from memory,
    and returns metadata as a Python list.

    Args:
        input_pdf_path: Path to the downloaded source PDF file.
        temp_page_images_dir: A temporary local folder to store full page images for YOLO.
        s3_client: The boto3 S3 client instance.
        s3_bucket: The name of the S3 output bucket.
        job_id: The unique ID for this job, used for naming S3 objects.
        yolo_model_path: Path to the trained YOLO model file.

    Returns:
        A tuple containing:
        - A list of metadata dictionaries for each cropped product.
        - The S3 prefix (folder) where cropped images were uploaded.
    """
    logger.info("--- Stage 1: Starting Product Detection & In-Memory Upload ---")
    
    
    output_images_s3_prefix = s3_prefix_for_crops

    try:
        yolo_model = YOLO(yolo_model_path)
    except Exception as e:
        logger.error(f"Error loading YOLO model '{yolo_model_path}': {e}")
        raise

    all_crops_metadata = []
    
    logger.info(f"\nProcessing PDF: {input_pdf_path.name}")
    try:
        pdf_doc = fitz.open(input_pdf_path)
    except Exception as e:
        logger.error(f"  - Failed to open PDF '{input_pdf_path.name}': {e}")
        raise

    for page_num in range(len(pdf_doc)):
        page = pdf_doc.load_page(page_num)
        logger.info(f"  - Processing Page {page_num + 1}/{len(pdf_doc)}")
        
        page_image_path = temp_page_images_dir / f"{input_pdf_path.stem}_p{page_num + 1}.png"
        
        try:
            pix = page.get_pixmap(dpi=300)
            page_image = PIL_Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            page_image.save(page_image_path)
        except Exception as e:
            logger.error(f"    - Failed to render page to image: {e}")
            continue

        results = yolo_model(page_image_path, verbose=False, conf=0.40)
        product_boxes = [box.xyxy[0].int().tolist() for r in results for box in r.boxes]

        if not product_boxes:
            logger.info("    - No products found on this page.")
            continue
        
        logger.info(f"    - Detected {len(product_boxes)} products. Cropping and uploading to S3...")

        for prod_idx, box in enumerate(product_boxes, 1):
            try:
                cropped_image_pil = page_image.crop(tuple(box))
                
                # Create an in-memory file buffer
                in_mem_file = io.BytesIO()
                cropped_image_pil.save(in_mem_file, format="PNG")
                in_mem_file.seek(0) 
                
                # Define S3 object key
                cropped_filename = f"{input_pdf_path.stem}_p{page_num + 1}_prod{prod_idx}.png"
                s3_key = f"{output_images_s3_prefix}/{cropped_filename}"

                # Upload the in-memory buffer to S3
                s3_client.upload_fileobj(in_mem_file, s3_bucket, s3_key)
                s3_url = f"https://{s3_bucket}.s3.amazonaws.com/{s3_key}"
                logger.info(f"      - Uploaded {cropped_filename} to S3.")

                # Store S3 URL in metadata, NOT local path
                all_crops_metadata.append({
                    "source_pdf": input_pdf_path.name,
                    "page_number": page_num + 1,
                    "bounding_box": box,
                    "cropped_image_s3_key": s3_key, 
                    "cropped_image_s3_url": s3_url
                })
            except Exception as e:
                logger.error(f"      - Failed to crop/upload product {prod_idx}: {e}")
    pdf_doc.close()

    if all_crops_metadata:
        logger.info(f"\n--- Stage 1 Complete --- \nTotal products cropped and uploaded: {len(all_crops_metadata)}.")
        return all_crops_metadata, output_images_s3_prefix
    else:
        logger.warning("\n--- Stage 1 Finished --- \nNo products were detected across the entire PDF.")
        raise ValueError("No products detected in the PDF.")