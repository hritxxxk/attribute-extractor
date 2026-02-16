import csv
import io
import logging
import boto3

logger = logging.getLogger(__name__)

def create_and_upload_final_csv(
    final_metadata_list: list,
    s3_client: boto3.client,
    s3_bucket: str,
    s3_output_prefix: str
) -> str:
    """
    Takes the final, fully enriched list of product data, creates a CSV in-memory,
    and uploads it to the structured path in S3.

    Args:
        final_metadata_list: The list of product data from the last stage.
        s3_client: The initialized boto3 S3 client.
        s3_bucket: The name of the S3 bucket for outputs.
        s3_output_prefix: The S3 key prefix for the output folder.

    Returns:
        The S3 URL of the final CSV file.
    """
    logger.info("--- Stage 5: Creating and Uploading Final CSV ---")

    if not final_metadata_list:
        raise ValueError("Cannot create CSV from an empty list of products.")

    csv_headers = [
        "product_name",
        "cropped_image_url",
        "pim_matched_category",
        "ai_short_description",
        "price",
        "discount",
        "global_details", 
        "inferred_key_attributes",
        "general_explicit_attributes",
        "advanced_visual_attributes",
        "source_pdf",
        "page_number",
        "bounding_box"
    ]
    
    output_stream = io.StringIO()
    writer = csv.writer(output_stream)
    writer.writerow(csv_headers)

    for item in final_metadata_list:
        main_row = [
            item.get("product_name", "N/A"),
            item.get("cropped_image_s3_url", "N/A"), 
            item.get("pim_matched_category", "N/A"),
            item.get("ai_short_description", ""),
            item.get("price_details_str", "N/A"), 
            item.get("discount_str", "N/A"),     
            item.get("global_details", "N/A"), 
            item.get("inferred_key_attributes_str", ""),
            item.get("general_explicit_attributes_str", ""),
            item.get("advanced_visual_attributes_str", ""),
            item.get("source_pdf", "N/A"),
            item.get("page_number", "N/A"),
            item.get("bounding_box_str", "N/A")
        ]
        writer.writerow(main_row)

    logger.info(f"\n--- Finalizing CSV and Uploading to S3 ---")
    
    csv_content = output_stream.getvalue()
    csv_s3_key = f"{s3_output_prefix}/final_results.csv"

    try:
        s3_client.put_object(
            Bucket=s3_bucket,
            Key=csv_s3_key,
            Body=csv_content.encode('utf-8'),
            ContentType='text/csv'
        )
        final_csv_s3_url = f"https://{s3_bucket}.s3.amazonaws.com/{csv_s3_key}"
        logger.info(f"Final CSV successfully uploaded to: {final_csv_s3_url}")
        return final_csv_s3_url
    except Exception as e:
        logger.error(f"Failed to upload final CSV to S3: {e}")
        raise