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
API_CALL_DELAY_SECONDS = 5 

# --- HELPER & API FUNCTIONS ---

def extract_json_from_response(raw_text: str) -> str | None:
    """Safely extracts a JSON string from a larger text block."""
    match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    if match:
        return match.group(0)
    return None

def analyze_product_image_minimally(image_bytes: bytes, model: GenerativeModel) -> dict | None:
    """Stage 2.1: Minimal call to get just name, category, and price from image bytes."""
    prompt = '''Analyze the product image. Return ONLY a JSON object with: {"product_name": "...", "product_category": "...", "price_details": {"sale_price": "...", "original_price": "..."}}'''
    try:
        image_part = Part.from_data(mime_type="image/png", data=image_bytes)
        response = model.generate_content([image_part, prompt], safety_settings={c: HarmBlockThreshold.BLOCK_NONE for c in HarmCategory})
        if response and response.text:
            raw_json = extract_json_from_response(response.text)
            return json.loads(raw_json) if raw_json else None
    except Exception as e:
        logger.error(f"    - Minimal analysis (2.1) failed: {e}")
    return None

def generate_specific_4_level_hierarchy(p_name: str, p_cat: str, model: GenerativeModel) -> str:
    """
    Stage 2.2: Generates a highly specific 4-level path using Gemini.
    """
    prompt = f'''You are a world-class eCommerce taxonomist. Your task is to create a plausible and highly specific **4-level** hierarchical category path for the given product.

**Instructions for each level:**
-   **Level 1:** The broad store department (e.g., Groceries, Electronics, Health & Beauty).
-   **Level 2:** The specific aisle or major section within that department.
-   **Level 3:** The primary product category.
-   **Level 4:** The specific **product sub-type**, which should be derived from the product name itself.

Use the examples to guide your thinking precisely.

**Example 1:**
-   Product Name: "Nido Milk Powder Fortified 2.1kg"
-   General Category: "Dairy"
-   Your Output: {{"generated_path": "Groceries > Dairy & Chilled > Milk & Cream > Powdered Milk"}}

**Example 2:**
-   Product Name: "St. Ives Renewing Body Lotion Collagen & Elastin"
-   General Category: "Skincare"
-   Your Output: {{"generated_path": "Health & Beauty > Personal Care > Body Care > Scented Body Lotion"}}

**Example 3:**
-   Product Name: "Pampers Premium Care Pants, Size 4"
-   General Category: "Baby Diapers"
-   Your Output: {{"generated_path": "Baby & Toddler > Diapering > Disposable Diapers > Nappy Pants"}}

**Your Task:**

-   Product Name: "{p_name}"
-   General Category: "{p_cat}"

Return ONLY a single, clean JSON object with your generated 4-level path.
'''
    try:
        response = model.generate_content([prompt], safety_settings={c: HarmBlockThreshold.BLOCK_NONE for c in HarmCategory})
        if response and response.text:
            result_json = json.loads(extract_json_from_response(response.text))
            return result_json.get("generated_path", "Generation Failed")
    except Exception as e:
        logger.error(f"    - Hierarchy generation (2.2) failed: {e}")
    return "Error - API Failure"


def run_stage_2a(
    input_metadata_list: list,
    s3_client: boto3.client,
    s3_bucket: str
) -> list:
    """
    Generates a 4-level category path for each product using Gemini.
    It downloads images from S3 into memory for processing.

    Args:
        input_metadata_list: A list of metadata dictionaries from stage 1.
        s3_client: The initialized boto3 S3 client.
        s3_bucket: The S3 bucket where cropped images are stored.

    Returns:
        The modified list of metadata dictionaries, now including path information.
    """
    logger.info("--- Stage 2a: Starting 4-Level Path Generation from S3 Images ---")
    
    try:
        
        vertexai.init(project=PROJECT_ID, location=LOCATION)
        gemini_model = GenerativeModel(GEMINI_MODEL)
    except Exception as e:
        logger.error(f"Vertex AI Initialization Failed: {e}", exc_info=True)
        raise

    if not input_metadata_list:
        logger.warning("Stage 2a received an empty list of products. Nothing to do.")
        return []

    logger.info(f"Found {len(input_metadata_list)} products to generate paths for.")
    
    processed_items = []

    for idx, item in enumerate(input_metadata_list):
        logger.info(f"\nProcessing item {idx + 1}/{len(input_metadata_list)} from S3 key: {item.get('cropped_image_s3_key')}")
        
        # Download image from S3 into an in-memory buffer
        try:
            image_buffer = io.BytesIO()
            s3_client.download_fileobj(s3_bucket, item['cropped_image_s3_key'], image_buffer)
            image_buffer.seek(0)
            image_bytes = image_buffer.read()
        except Exception as e:
            logger.error(f"  - Failed to download image from S3: {e}. Skipping item.")
            continue

        time.sleep(API_CALL_DELAY_SECONDS)
        analysis = analyze_product_image_minimally(image_bytes, gemini_model)
        if not analysis:
            logger.warning("  - Stage 2.1 (Analysis) failed. Skipping item.")
            item['generated_path'] = 'FAILED_ANALYSIS' 
            processed_items.append(item)
            continue
        
        product_name = analysis.get("product_name", "N/A")
        gemini_category = analysis.get("product_category", "N/A")
        logger.info(f"  - Analysis Result: '{product_name}' (Generic Category: '{gemini_category}')")

        time.sleep(API_CALL_DELAY_SECONDS)
        generated_path = generate_specific_4_level_hierarchy(product_name, gemini_category, gemini_model)
        logger.info(f"  - Generated 4-Level Path: '{generated_path}'")
        
        item.update({
            "product_name": product_name,
            "gemini_product_category": gemini_category, 
            "price_details": analysis.get("price_details", {}),
            "generated_path": generated_path
        })
        processed_items.append(item)

    if not processed_items:
        logger.error("Stage 2a failed to process any items.")
        raise ValueError("All items failed during path generation in Stage 2a.")

    logger.info(f"\n--- Stage 2a Complete ---")
    return processed_items