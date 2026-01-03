import asyncio
import aiofiles
import json
from pathlib import Path
from datetime import datetime
from typing import List, Optional, Dict, Any
from crawl4ai import AsyncWebCrawler
from src.schemas import RawScrapeResponse
from sim.config import (
    MAX_CONCURRENT_REQUESTS,
    MAX_RETRIES,
    RETRY_DELAY_SECONDS,
    BROWSER_HEADLESS,
    BROWSER_TIMEOUT_SECONDS,
    WAIT_FOR_SELECTOR,
)

class Crawler:
    def __init__(self):
        self.crawler = None
        self.semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
        self.raw_dir = Path("data/raw")
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.stats = {
            'success': 0,
            'failed': 0,
            'retries': 0,
            'total': 0
        }
    
    async def __aenter__(self):
        self.crawler = AsyncWebCrawler(
            headless=BROWSER_HEADLESS,
            verbose=False
        )
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.crawler:
            await self.crawler.close()
    
    async def _save_raw_response(self, url: str, data: dict, error: Optional[str] = None):
        timestamp = datetime.now().isoformat().replace(':', '-')
        url_hash = abs(hash(url)) % 100000
        filename = f"{timestamp}_{url_hash}.json"
        filepath = self.raw_dir / filename
        
        save_data = {
            'url': url,
            'timestamp': timestamp,
            'data': data,
            'error': error
        }
        
        async with aiofiles.open(filepath, 'w') as f:
            await f.write(json.dumps(save_data, indent=2, default=str))
    
    async def scrape_url(self, url: str, retry_count: int = 0) -> RawScrapeResponse:
        async with self.semaphore:
            try:
                result = await self.crawler.arun(
                    url=url,
                    wait_for=WAIT_FOR_SELECTOR if WAIT_FOR_SELECTOR else None,
                    delay=0,
                    timeout=BROWSER_TIMEOUT_SECONDS * 1000 if BROWSER_TIMEOUT_SECONDS else None,
                    cache_mode='none',
                    process_iframes=False,
                    remove_overlay_elements=True
                )
                
                success = getattr(result, 'success', False) if hasattr(result, 'success') else True
                markdown = getattr(result, 'markdown', '') or ''
                status_code = getattr(result, 'status_code', 200) if hasattr(result, 'status_code') else 200
                
                metadata = {}
                if hasattr(result, 'metadata') and result.metadata:
                    metadata = {
                        'title': result.metadata.get('title', ''),
                        'description': result.metadata.get('description', ''),
                        'author': result.metadata.get('author', ''),
                        'keywords': result.metadata.get('keywords', ''),
                    }
                
                response = RawScrapeResponse(
                    url=url,
                    success=success,
                    markdown=markdown,
                    metadata=metadata,
                    extract=None,
                    error=None,
                    http_status_code=status_code,
                    scraped_at=datetime.now()
                )
                
                await self._save_raw_response(url, response.model_dump())
                self.stats['success'] += 1
                self.stats['total'] += 1
                return response
                
            except Exception as e:
                if retry_count < MAX_RETRIES:
                    await asyncio.sleep(RETRY_DELAY_SECONDS * (2 ** retry_count))
                    self.stats['retries'] += 1
                    return await self.scrape_url(url, retry_count + 1)
                else:
                    error_response = RawScrapeResponse(
                        url=url,
                        success=False,
                        markdown=None,
                        metadata={},
                        extract=None,
                        error=str(e),
                        http_status_code=None,
                        scraped_at=datetime.now()
                    )
                    await self._save_raw_response(url, error_response.model_dump(), str(e))
                    self.stats['failed'] += 1
                    self.stats['total'] += 1
                    return error_response
    
    async def scrape_with_extraction(self, url: str, schema: dict) -> RawScrapeResponse:
        async with self.semaphore:
            try:
                result = await self.crawler.arun(
                    url=url,
                    wait_for=WAIT_FOR_SELECTOR if WAIT_FOR_SELECTOR else None,
                    delay=0,
                    timeout=BROWSER_TIMEOUT_SECONDS * 1000 if BROWSER_TIMEOUT_SECONDS else None,
                    extraction_strategy='llm',
                    extraction_schema=schema,
                    cache_mode='none',
                    process_iframes=False,
                    remove_overlay_elements=True
                )
                
                success = getattr(result, 'success', False) if hasattr(result, 'success') else True
                markdown = getattr(result, 'markdown', '') or ''
                status_code = getattr(result, 'status_code', 200) if hasattr(result, 'status_code') else 200
                
                metadata = {}
                if hasattr(result, 'metadata') and result.metadata:
                    metadata = {
                        'title': result.metadata.get('title', ''),
                        'description': result.metadata.get('description', ''),
                        'author': result.metadata.get('author', ''),
                        'keywords': result.metadata.get('keywords', ''),
                    }
                
                extract_data = None
                if hasattr(result, 'extracted_content') and result.extracted_content:
                    extract_data = result.extracted_content
                elif hasattr(result, 'extract') and result.extract:
                    extract_data = result.extract
                
                response = RawScrapeResponse(
                    url=url,
                    success=success,
                    markdown=markdown,
                    metadata=metadata,
                    extract=extract_data,
                    error=None,
                    http_status_code=status_code,
                    scraped_at=datetime.now()
                )
                
                await self._save_raw_response(url, response.model_dump())
                self.stats['success'] += 1
                self.stats['total'] += 1
                return response
                
            except Exception as e:
                error_response = RawScrapeResponse(
                    url=url,
                    success=False,
                    markdown=None,
                    metadata={},
                    extract=None,
                    error=str(e),
                    http_status_code=None,
                    scraped_at=datetime.now()
                )
                await self._save_raw_response(url, error_response.model_dump(), str(e))
                self.stats['failed'] += 1
                self.stats['total'] += 1
                return error_response
    
    async def scrape_multiple(self, urls: List[str], use_extraction: bool = False, schema: Optional[dict] = None) -> List[RawScrapeResponse]:
        if use_extraction and schema:
            tasks = [self.scrape_with_extraction(url, schema) for url in urls]
        else:
            tasks = [self.scrape_url(url) for url in urls]
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        processed_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                error_response = RawScrapeResponse(
                    url=urls[i],
                    success=False,
                    markdown=None,
                    metadata={},
                    extract=None,
                    error=str(result),
                    http_status_code=None,
                    scraped_at=datetime.now()
                )
                processed_results.append(error_response)
            else:
                processed_results.append(result)
        
        return processed_results
    
    def get_stats(self) -> Dict[str, int]:
        return self.stats.copy()

