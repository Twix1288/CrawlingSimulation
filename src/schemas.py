from pydantic import BaseModel, HttpUrl, field_validator, Field
from datetime import datetime
from typing import Optional, Dict, Any, List

class RawScrapeResponse(BaseModel):
    url: str = Field(description="The URL that was scraped")
    success: bool = Field(description="Whether the scrape was successful")
    markdown: Optional[str] = Field(default=None, description="Markdown content of the page")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Page metadata (title, description, etc.)")
    extract: Optional[Dict[str, Any]] = Field(default=None, description="Extracted data if using extraction feature")
    error: Optional[str] = Field(default=None, description="Error message if scrape failed")
    http_status_code: Optional[int] = Field(default=None, description="HTTP status code")
    scraped_at: datetime = Field(default_factory=datetime.now, description="When the scrape occurred")
    
    @field_validator('url')
    @classmethod
    def validate_url(cls, v: str) -> str:
        if not v.startswith(('http://', 'https://')):
            raise ValueError('URL must start with http:// or https://')
        return v

class ExtractedQA(BaseModel):
    source_url: HttpUrl = Field(description="The URL of the source document")
    question: str = Field(description="The extracted question")
    answer: str = Field(description="The extracted answer")
    source_text: str = Field(description="The source text from markdown")
    confidence_score: float = Field(ge=0.0, le=1.0, description="Confidence score of extraction (0.0-1.0)")
    extraction_method: Optional[str] = Field(default=None, description="Method used for extraction (e.g., 'llm', 'rule-based')")
    extracted_at: datetime = Field(default_factory=datetime.now, description="When extraction occurred")
    
    @field_validator('question', 'answer')
    @classmethod
    def validate_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError('Question and answer cannot be empty')
        return v.strip()
    
    @field_validator('source_text')
    @classmethod
    def validate_source_text_exists(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError('Source text cannot be empty')
        return v.strip()
    
    @field_validator('source_url', mode='before')
    @classmethod
    def validate_source_url(cls, v) -> str:
        if isinstance(v, str) and not v.startswith(('http://', 'https://')):
            raise ValueError('Source URL must start with http:// or https://')
        return v


class QAPair(BaseModel):
    source_url: HttpUrl = Field(description="The URL of the source document")
    question: str = Field(description="The question to answer")
    answer: str = Field(description="The answer to the question")
    source_text: str = Field(description="The cleaned source text")
    source_title: Optional[str] = Field(default=None, description="Title of the source page")
    source_description: Optional[str] = Field(default=None, description="Description of the source page")
    source_content: Optional[str] = Field(default=None, description="Full content of the source page")
    confidence_score: float = Field(ge=0.0, le=1.0, description="Confidence score (0.0-1.0)")
    source_created_at: Optional[datetime] = Field(default=None, description="When source was created (if available)")
    source_updated_at: Optional[datetime] = Field(default=None, description="When source was updated (if available)")
    scraped_at: datetime = Field(default_factory=datetime.now, description="When the QA pair was scraped")
    
    @field_validator('source_url', mode='before')
    @classmethod
    def validate_source_url(cls, v) -> str:
        if isinstance(v, str) and not v.startswith(('http://', 'https://')):
            raise ValueError('Source URL must start with http:// or https://')
        return v
    
    @field_validator('question', 'answer')
    @classmethod
    def validate_quality_lengths(cls, v: str, info) -> str:
        field_name = info.field_name
        min_length = 20 if field_name == 'question' else 20
        
        if len(v.strip()) < min_length:
            raise ValueError(f'{field_name.capitalize()} must be at least {min_length} characters long')
        return v.strip()
    
    @field_validator('source_text')
    @classmethod
    def validate_source_text_quality(cls, v: str) -> str:
        if len(v.strip()) < 100:
            raise ValueError('Source text must be at least 100 characters long')
        return v.strip()
    
    @field_validator('source_title', 'source_description', mode='after')
    @classmethod
    def validate_optional_fields(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and len(v.strip()) < 10:
            raise ValueError('Source title and description must be at least 10 characters if provided')
        return v.strip() if v else None
    
    @field_validator('confidence_score')
    @classmethod
    def validate_confidence_threshold(cls, v: float, info) -> float:
        from sim.config import MIN_CONFIDENCE_SCORE
        if v < MIN_CONFIDENCE_SCORE:
            raise ValueError(f'Confidence score {v} below minimum threshold {MIN_CONFIDENCE_SCORE}')
        return v
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


def raw_to_extracted(raw: RawScrapeResponse) -> Optional[ExtractedQA]:
    if not raw.success or not raw.extract:
        return None
    
    extract_data = raw.extract
    question = extract_data.get('question', '')
    answer = extract_data.get('answer', '')
    confidence = extract_data.get('confidence_score', 0.5)
    
    if not question or not answer:
        return None
    
    return ExtractedQA(
        source_url=raw.url,
        question=question,
        answer=answer,
        source_text=raw.markdown or '',
        confidence_score=confidence,
        extraction_method=extract_data.get('extraction_method'),
        extracted_at=raw.scraped_at
    )


def extracted_to_final(extracted: ExtractedQA, metadata: Optional[Dict[str, Any]] = None) -> QAPair:
    metadata = metadata or {}
    return QAPair(
        source_url=extracted.source_url,
        question=extracted.question,
        answer=extracted.answer,
        source_text=extracted.source_text,
        source_title=metadata.get('title'),
        source_description=metadata.get('description'),
        source_content=metadata.get('content'),
        confidence_score=extracted.confidence_score,
        source_created_at=metadata.get('created_at'),
        source_updated_at=metadata.get('updated_at'),
        scraped_at=extracted.extracted_at
    )
