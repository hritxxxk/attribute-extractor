# app/models.py
import uuid
from sqlalchemy import Column, String, DateTime, Enum as SQLAlchemyEnum, ForeignKey, Text
# from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.types import UUID 
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import enum
from .database import Base

class JobStatus(str, enum.Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"

class Job(Base):
    __tablename__ = "jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    input_pdf_url = Column(String, nullable=False)
    output_csv_url = Column(String, nullable=True)
    output_images_prefix = Column(String, nullable=True) # S3 prefix for the folder
    status = Column(SQLAlchemyEnum(JobStatus), nullable=False, default=JobStatus.PENDING)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # This creates a relationship so you can easily access all products for a job
    products = relationship("ProductData", back_populates="job")


class ProductData(Base):
    __tablename__ = "product_data"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), nullable=False, index=True)

    # --- Columns to store the final, flattened data ---
    product_name = Column(String, nullable=False)
    cropped_image_url = Column(String, nullable=True)
    pim_matched_category = Column(String, nullable=True)
    ai_short_description = Column(Text, nullable=True)
    price = Column(String, nullable=True)
    discount = Column(String, nullable=True)
    global_details = Column(Text, nullable=True)
    inferred_key_attributes = Column(Text, nullable=True)
    general_explicit_attributes = Column(Text, nullable=True)
    advanced_visual_attributes = Column(Text, nullable=True)
    source_pdf = Column(String, nullable=True)
    page_number = Column(String, nullable=True) # Storing as string for flexibility
    bounding_box = Column(String, nullable=True)
    
    # This defines the other side of the relationship
    job = relationship("Job", back_populates="products")