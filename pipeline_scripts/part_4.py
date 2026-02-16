import os
import time
import google.generativeai as genai
import logging
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


try:
   
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY environment variable not found or is empty.")
    genai.configure(api_key=GEMINI_API_KEY)
    logger.info("Successfully configured google.generativeai with API key.")
except ValueError as e:
    logger.error(f"CRITICAL: Failed to configure google.generativeai - {e}")
    

def fetch_global_details(product_name: str, model) -> str:
    """
    Calls the Gemini API (google.generativeai) to fetch web-based details.
    """
    prompt = f"""
    You are a highly efficient data extraction bot. Your task is to analyze the given product name and return a single line of structured data based on information from the web.

    **RULES:**
    1. The output MUST be a single line.
    2. Use a pipe symbol " | " as a separator between attributes.
    3. Do NOT include any introductory text like "Here are the details:" or any explanations.
    4. Strictly do NOT include "Price" or any pricing information.
    5. Generate attributes which you think might be necessary for the particular product category.
    6. The final attribute must be "Description", providing a concise, one-sentence summary of the product.

    **EXAMPLE:**
    Input: "Samsung S25 ULTRA"
    Output: Brand: Samsung | Model: S25 ULTRA | Storage Capacity: 256 GB | Screen Size: 6.9 inches | Network Connectivity: 5G | Color: Light Silver | Included Accessories: S Pen Stylus | Description: A flagship smartphone featuring a large dynamic display, advanced camera system, and integrated S Pen for enhanced productivity and creativity.

    **TASK:**
    Now, provide the structured data for the following product: "{product_name}"
    """
    try:
        response = model.generate_content(prompt)
        return response.text.strip() if response.text else "No details found."
    except Exception as e:
        logger.error(f"  -> An error occurred while fetching details for '{product_name}': {e}")
        return "Error: Could not retrieve details."

def run_stage_4(input_metadata_list: list) -> list:
    """
    Performs the final global enrichment step using web-sourced data.

    Args:
        input_metadata_list: The list of product data from stage 3.

    Returns:
        The final, fully enriched list of product data.
    """
    logger.info("--- Stage 4: Starting Global Product Detail Enrichment ---")

    model = genai.GenerativeModel('gemini-1.5-flash')

    for idx, item in enumerate(input_metadata_list):
        product_name = item.get("product_name", "N/A")
        if product_name == "N/A":
            logger.warning(f"  - Skipping item {idx+1} due to missing product name.")
            item["global_details"] = "N/A - Missing Product Name"
            continue

        logger.info(f"[{idx+1}/{len(input_metadata_list)}] Fetching global details for: {product_name}...")
        
        details = fetch_global_details(product_name, model)
        
        item["global_details"] = details
        
        time.sleep(1)

    logger.info("\n--- Stage 4 Complete ---")
    return input_metadata_list