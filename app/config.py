from pydantic_settings import BaseSettings, SettingsConfigDict
from dotenv import load_dotenv
import os

# Explicitly load the .env file into the environment
load_dotenv(dotenv_path="../.env")

class Settings(BaseSettings):
    DATABASE_URL: str
    AWS_REGION: str
    S3_BUCKET_INPUT: str
    S3_BUCKET_OUTPUT: str

    model_config = SettingsConfigDict(env_file="../.env") # Go up one level to find .env

settings = Settings()