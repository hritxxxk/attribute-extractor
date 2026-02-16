import json
from pathlib import Path
import pandas as pd
import numpy as np
import re
from unidecode import unidecode
from sentence_transformers import SentenceTransformer, util
import logging

logger = logging.getLogger(__name__)

MODEL_NAME = "all-MiniLM-L6-v2"
def preprocess_text(text: str) -> str:
    if pd.isna(text):
        return ""
    text = str(text).lower().strip()
    text = unidecode(text)  
    text = re.sub(r'[^a-zA-Z0-9 &/>]', '', text)  
    text = text.replace("&", " and ").replace(">", " ") 
    text = re.sub(r'\s+', ' ', text)  
    return text.strip()
    
def run_stage_2b(
    input_metadata_list: list,
    pim_taxonomy_path: Path
) -> list:
    """
    Maps generated category paths to the master PIM taxonomy.
    Accepts and returns data as an in-memory list.
    """
    logger.info("--- Stage 2b: Starting Local PIM Taxonomy Mapping ---")
    if not pim_taxonomy_path.exists():
        logger.error(f"Error: Master PIM taxonomy file '{pim_taxonomy_path}' not found.")
        raise FileNotFoundError(f"PIM Taxonomy file not found: {pim_taxonomy_path}")

    if not input_metadata_list:
        raise ValueError("Input list for Stage 2b is empty.")
        
    source_df = pd.DataFrame(input_metadata_list)
    pim_taxonomy_df = pd.read_csv(pim_taxonomy_path)

    source_df["processed_path"] = source_df["generated_path"].apply(preprocess_text)
    pim_taxonomy_df["processed_category"] = pim_taxonomy_df["Category_Path"].apply(preprocess_text)

    logger.info(f"Loading sentence transformer model '{MODEL_NAME}'...")
    model = SentenceTransformer(MODEL_NAME)
    source_embeddings = model.encode(source_df["processed_path"].tolist(), convert_to_tensor=True, show_progress_bar=False)
    pim_embeddings = model.encode(pim_taxonomy_df["processed_category"].tolist(), convert_to_tensor=True, show_progress_bar=False)
    similarities = util.pytorch_cos_sim(source_embeddings, pim_embeddings)

    for idx in range(len(source_df)):
        best_match_idx = np.argmax(similarities[idx].cpu().numpy())
        matched_row = pim_taxonomy_df.iloc[best_match_idx]
        
        # Update the original list item directly
        input_metadata_list[idx].update({
            "pim_matched_category": matched_row.get("Category_Path", "N/A"),
            "browse_node_id": matched_row.get("Browse Node ID", ""),
            "product_type": matched_row.get("PRODUCT_TYPE", "")
        })
        
    logger.info(f"\n--- Stage 2b Complete --- \nSuccessfully mapped {len(input_metadata_list)} products.")
    return input_metadata_list