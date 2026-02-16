import uuid
from pydantic import BaseModel
from datetime import datetime
from typing import Optional, List
from .models import JobStatus

class JobBase(BaseModel):
    id: uuid.UUID
    status: JobStatus
    input_pdf_url: str
    created_at: datetime

class JobDetails(JobBase):
    output_csv_url: Optional[str] = None
    output_image_urls: Optional[List[str]] = None 

    class Config:
        from_attributes = True 