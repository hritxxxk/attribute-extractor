import json
import re
import time
import io
from pathlib import Path
import vertexai
from vertexai.generative_models import GenerativeModel, Part, HarmCategory, HarmBlockThreshold
import logging
import boto3

logger = logging.getLogger(__name__)

# --- CONFIGURATION ---
PROJECT_ID = "ecom-pim-poc"
LOCATION = "us-central1"
GEMINI_MODEL = "gemini-2.0-flash-001"
API_CALL_DELAY_SECONDS = 3


def extract_json_from_response(raw_text: str) -> str | None:
    """Safely extracts a JSON string from a larger text block."""
    match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    if match:
        return match.group(0)
    return None

def calculate_discount(price_details: dict) -> str:
    """Calculates the percentage discount if a sale price is lower than the original."""
    if not isinstance(price_details, dict):
        return "N/A"
    try:
        sale = float(re.sub(r'[^\d.]', '', str(price_details.get("sale_price", "0"))))
        orig = float(re.sub(r'[^\d.]', '', str(price_details.get("original_price", "0"))))
        if orig > 0 and sale < orig:
            return f"{((orig - sale) / orig) * 100:.0f}%"
        return "0%"
    except (ValueError, TypeError, ZeroDivisionError):
        return "N/A"

def format_attributes(attributes: list) -> str:
    """Formats a list of attribute dicts into a pipe-separated string."""
    if not isinstance(attributes, list):
        return ""
    return " | ".join([f"{attr.get('name', '').strip()}: {attr.get('value', '').strip()}" for attr in attributes])

def format_bounding_box(box_list: list) -> str:
    """Formats a bounding box list into a human-readable string."""
    if not isinstance(box_list, list) or len(box_list) != 4:
        return "N/A"
    x1, y1, x2, y2 = box_list
    return f"(x1={x1}, y1={y1}, x2={x2}, y2={y2})"

def format_price_details(price_details: dict) -> str:
    """Formats the price dictionary into a user-friendly string."""
    if not isinstance(price_details, dict):
        return "N/A"
    
    sale_price = price_details.get("sale_price")
    original_price = price_details.get("original_price")
    
    sale_price_str = str(sale_price) if sale_price not in [None, "N/A"] else ""
    original_price_str = str(original_price) if original_price not in [None, "N/A"] else ""

    if original_price_str and original_price_str != sale_price_str:
        return f"Sale: {sale_price_str} (Original: {original_price_str})"
    elif sale_price_str:
        return f"Price: {sale_price_str}"
    else:
        return "N/A"

def enrich_product_with_self_correction(image_bytes: bytes, product_name: str, pim_category: str, model: GenerativeModel) -> dict | None:
    """
    Attempts to extract attributes from image bytes, and if the JSON is invalid, asks the model to fix its own mistake.
    """
    generation_prompt = f'''You are a world-class product data enrichment specialist. Your task is to generate a complete set of attributes for a product, using its image and confirmed PIM category.

**Product Context:**
- **Product Name:** "{product_name}"
- **Final PIM Category:** "{pim_category}"

**Your Expert Task:**
1.  **Infer Key Attributes:** Based on the Final PIM Category, determine the most critical attributes for a customer.
2.  **Extract General Attributes (OCR):** Find all other text on the packaging describing features or specifications.
3.  **Advanced Visual Analysis:** Describe the product's appearance, packaging details, and the image composition.
4.  **Write AI Description:** Write a compelling, one-sentence marketing description.

**Return ONLY a single, clean JSON object.**
{{
  "inferred_key_attributes": [ {{"name": "...", "value": "..."}} ],
  "general_explicit_attributes": [ {{"name": "...", "value": "..."}} ],
  "advanced_visual_attributes": [ {{"name": "...", "value": "..."}} ],
  "ai_short_description": "..."
}}
'''
    try:
        image_part = Part.from_data(mime_type="image/png", data=image_bytes)
        response = model.generate_content([image_part, generation_prompt], safety_settings={c: HarmBlockThreshold.BLOCK_NONE for c in HarmCategory})
        json_str = extract_json_from_response(response.text)
        if json_str:
            return json.loads(json_str)
        else:
            raise json.JSONDecodeError("No JSON object found in response", response.text, 0)
    except json.JSONDecodeError as e:
        logger.warning(f"  - Initial JSON parsing failed: {e}. Attempting self-correction...")
        broken_json_text = response.text
    except Exception as e:
        logger.error(f"    - Initial enrichment API call failed: {e}")
        return None

    logger.info("  - Sending broken JSON back to the model for correction...")
    correction_prompt = f"The following text is a broken JSON object. Please fix it and return ONLY the corrected, valid JSON object.\n\nBroken JSON:\n```json\n{broken_json_text}\n```"
    try:
        time.sleep(API_CALL_DELAY_SECONDS)
        correction_response = model.generate_content([correction_prompt], safety_settings={c: HarmBlockThreshold.BLOCK_NONE for c in HarmCategory})
        json_str = extract_json_from_response(correction_response.text)
        if json_str:
            logger.info("  - Self-correction successful!")
            return json.loads(json_str)
        else:
            logger.error("  - Self-correction failed: No JSON block found in the corrected response.")
    except Exception as e:
        logger.error(f"  - Final JSON parsing after self-correction failed: {e}")
    return None

def run_stage_3(
    input_metadata_list: list,
    s3_client: boto3.client,
    s3_bucket: str
) -> list:
    """
    Performs enrichment from the product image and PIM category.
    This stage no longer creates the final CSV.

    Args:
        input_metadata_list: The list of product data from the previous stage.
        s3_client: The initialized boto3 S3 client.
        s3_bucket: The S3 bucket where cropped images are stored.

    Returns:
        The enriched list of metadata dictionaries, ready for the next stage.
    """
    logger.info("--- Stage 3: Starting Image-Based Attribute Enrichment ---")
    
    try:
        vertexai.init(project=PROJECT_ID, location=LOCATION)
        gemini_model = GenerativeModel(GEMINI_MODEL)
    except Exception as e:
        logger.error(f"Vertex AI Initialization Failed: {e}", exc_info=True)
        raise

    logger.info(f"Found {len(input_metadata_list)} mapped products to enrich.")

    for idx, item in enumerate(input_metadata_list):
        product_name = item.get('product_name', 'N/A')
        pim_category_for_context = item.get('pim_matched_category', 'Unknown')
        
        logger.info(f"\nEnriching item {idx + 1}/{len(input_metadata_list)}: {product_name}")

        enrichment_data = None
        if product_name != "N/A":
            try:
                image_buffer = io.BytesIO()
                s3_client.download_fileobj(s3_bucket, item['cropped_image_s3_key'], image_buffer)
                image_buffer.seek(0)
                image_bytes = image_buffer.read()
            except Exception as e:
                logger.error(f"  - Failed to download image from S3 for enrichment: {e}.")
            else:
                time.sleep(API_CALL_DELAY_SECONDS)
                enrichment_data = enrich_product_with_self_correction(
                    image_bytes,
                    product_name,
                    pim_category_for_context,
                    gemini_model
                )
        else:
            logger.warning(f"  - Skipping enrichment for item {idx+1} due to missing product name.")


        if enrichment_data:
            logger.info("  - Enrichment data successfully parsed.")
            # Update the item dictionary with the new, structured data
            item.update({
                "ai_short_description": enrichment_data.get("ai_short_description", ""),
                "inferred_key_attributes": enrichment_data.get("inferred_key_attributes", []),
                "general_explicit_attributes": enrichment_data.get("general_explicit_attributes", []),
                "advanced_visual_attributes": enrichment_data.get("advanced_visual_attributes", [])
            })
        else:
            logger.error("  - CRITICAL: Enrichment failed. Populating fields with FAILED.")
            item.update({
                "ai_short_description": "FAILED",
                "inferred_key_attributes": [],
                "general_explicit_attributes": [],
                "advanced_visual_attributes": []
            })
            
    logger.info(f"\n--- Stage 3 Complete ---")
    return input_metadata_list