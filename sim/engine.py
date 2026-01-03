import simpy
import random
import json
import statistics
from dataclasses import dataclass
from typing import Dict, Optional
from datetime import datetime
from sim.config import (
    MAX_CONCURRENT_REQUESTS,
    PROB_PAGE_FAILURE,
    AVG_RESPONSE_TIME_SECONDS,
    RESPONSE_TIME_STD_DEV,
    MIN_RESPONSE_TIME,
    MAX_RESPONSE_TIME,
    COST_PER_1000_PAGES,
    MAX_RETRIES,
    RETRY_DELAY_SECONDS,
)

@dataclass
class SimulationResult:
    total_pages: int
    successful_pages: int
    failed_pages: int
    total_time_hours: float
    total_cost: float
    avg_response_time: float
    success_rate: float
    avg_queue_wait_time: float = 0.0
    retry_count: int = 0

def scraping_process(env: simpy.Environment, api_capacity: simpy.Resource, results: Dict):
    with api_capacity.request() as req:
        yield req
        response_time = random.normalvariate(
            AVG_RESPONSE_TIME_SECONDS,
            RESPONSE_TIME_STD_DEV
        )
        response_time = max(MIN_RESPONSE_TIME, min(MAX_RESPONSE_TIME, response_time))
        yield env.timeout(response_time)
        if random.random() < PROB_PAGE_FAILURE:
            results['failed'] += 1
        else:
            results['successful'] += 1
            results['total_time'] += response_time


def scraping_process_with_retry(env: simpy.Environment, api_capacity: simpy.Resource, results: Dict, retry_count: int = 0):
    with api_capacity.request() as req:
        yield req
        
        response_time = max(MIN_RESPONSE_TIME, min(MAX_RESPONSE_TIME,
            random.normalvariate(AVG_RESPONSE_TIME_SECONDS, RESPONSE_TIME_STD_DEV)))
        yield env.timeout(response_time)
        
        if random.random() < PROB_PAGE_FAILURE:
            if retry_count < MAX_RETRIES:
                retry_delay = RETRY_DELAY_SECONDS * (2 ** retry_count)
                yield env.timeout(retry_delay)
                results['retry_count'] += 1
                yield from scraping_process_with_retry(env, api_capacity, results, retry_count + 1)
            else:
                results['failed'] += 1
        else:
            results['successful'] += 1
            results['total_time'] += response_time


def scraping_process_with_queue(env: simpy.Environment, api_capacity: simpy.Resource, results: Dict):
    request_time = env.now
    
    with api_capacity.request() as req:
        yield req
        queue_wait = env.now - request_time
        results['total_queue_wait'] += queue_wait
        
        response_time = max(MIN_RESPONSE_TIME, min(MAX_RESPONSE_TIME,
            random.normalvariate(AVG_RESPONSE_TIME_SECONDS, RESPONSE_TIME_STD_DEV)))
        yield env.timeout(response_time)
        
        if random.random() < PROB_PAGE_FAILURE:
            results['failed'] += 1
        else:
            results['successful'] += 1
            results['total_time'] += response_time

def run_simulation(num_pages: int, track_queue: bool = False, use_retries: bool = False) -> SimulationResult:
    env = simpy.Environment()
    api_capacity = simpy.Resource(env, capacity=MAX_CONCURRENT_REQUESTS)
    
    results = {
        'successful': 0,
        'failed': 0,
        'total_time': 0.0,
        'total_queue_wait': 0.0,
        'retry_count': 0
    }
    
    if use_retries:
        process_func = scraping_process_with_retry
    elif track_queue:
        process_func = scraping_process_with_queue
    else:
        process_func = scraping_process
    
    for _ in range(num_pages):
        env.process(process_func(env, api_capacity, results))
    
    env.run()
    
    if num_pages == 0:
        return SimulationResult(0, 0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)
    
    total_time_hours = results['total_time'] / 3600.0
    total_cost = (results['successful'] / 1000.0) * COST_PER_1000_PAGES
    avg_response_time = results['total_time'] / num_pages if num_pages > 0 else 0.0
    success_rate = results['successful'] / num_pages if num_pages > 0 else 0.0
    avg_queue_wait = results['total_queue_wait'] / num_pages if num_pages > 0 else 0.0
    
    return SimulationResult(
        total_pages=num_pages,
        successful_pages=results['successful'],
        failed_pages=results['failed'],
        total_time_hours=total_time_hours,
        total_cost=total_cost,
        avg_response_time=avg_response_time,
        success_rate=success_rate,
        avg_queue_wait_time=avg_queue_wait,
        retry_count=results['retry_count']
    )

def print_simulation_summary(result: SimulationResult):
    print(f"\n{'='*60}")
    print(f"SIMULATION RESULTS")
    print(f"{'='*60}")
    print(f"Total Pages: {result.total_pages}")
    print(f"Successful: {result.successful_pages}")
    print(f"Failed: {result.failed_pages}")
    print(f"Success Rate: {result.success_rate*100:.2f}%")
    print(f"Projected Time: {result.total_time_hours:.2f} hours")
    print(f"Projected Cost: ${result.total_cost:.2f}")
    print(f"Avg Response Time: {result.avg_response_time:.2f}s")
    if result.avg_queue_wait_time > 0:
        print(f"Avg Queue Wait Time: {result.avg_queue_wait_time:.2f}s")
    if result.retry_count > 0:
        print(f"Total Retries: {result.retry_count}")
    print(f"{'='*60}\n")

def run_multiple_simulations(num_pages: int, num_runs: int = 10, track_queue: bool = False, use_retries: bool = False) -> Dict:
    results_list = []
    
    print(f"Running {num_runs} simulations of {num_pages} pages each...")
    for i in range(num_runs):
        result = run_simulation(num_pages, track_queue, use_retries)
        results_list.append(result)
        if (i + 1) % max(1, num_runs // 10) == 0:
            print(f"  Completed {i+1}/{num_runs} runs...")
    
    costs = [r.total_cost for r in results_list]
    times = [r.total_time_hours for r in results_list]
    success_rates = [r.success_rate for r in results_list]
    
    stats = {
        'cost': {
            'mean': statistics.mean(costs),
            'min': min(costs),
            'max': max(costs),
            'std_dev': statistics.stdev(costs) if len(costs) > 1 else 0.0
        },
        'time': {
            'mean': statistics.mean(times),
            'min': min(times),
            'max': max(times),
            'std_dev': statistics.stdev(times) if len(times) > 1 else 0.0
        },
        'success_rate': {
            'mean': statistics.mean(success_rates),
            'min': min(success_rates),
            'max': max(success_rates),
            'std_dev': statistics.stdev(success_rates) if len(success_rates) > 1 else 0.0
        }
    }
    
    print(f"\n{'='*60}")
    print(f"MULTIPLE SIMULATION RESULTS ({num_runs} runs)")
    print(f"{'='*60}")
    print(f"Cost: ${stats['cost']['mean']:.2f} (range: ${stats['cost']['min']:.2f} - ${stats['cost']['max']:.2f}, std: ${stats['cost']['std_dev']:.2f})")
    print(f"Time: {stats['time']['mean']:.2f} hours (range: {stats['time']['min']:.2f} - {stats['time']['max']:.2f}, std: {stats['time']['std_dev']:.2f})")
    print(f"Success Rate: {stats['success_rate']['mean']*100:.2f}% (range: {stats['success_rate']['min']*100:.2f}% - {stats['success_rate']['max']*100:.2f}%, std: {stats['success_rate']['std_dev']*100:.2f}%)")
    print(f"{'='*60}\n")
    
    return stats

def export_results(result: SimulationResult, filename: Optional[str] = None):
    if filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"simulation_results_{timestamp}.json"
    
    data = {
        'timestamp': datetime.now().isoformat(),
        'total_pages': result.total_pages,
        'successful_pages': result.successful_pages,
        'failed_pages': result.failed_pages,
        'total_time_hours': result.total_time_hours,
        'total_cost': result.total_cost,
        'avg_response_time': result.avg_response_time,
        'success_rate': result.success_rate,
        'avg_queue_wait_time': result.avg_queue_wait_time,
        'retry_count': result.retry_count,
        'config': {
            'MAX_CONCURRENT_REQUESTS': MAX_CONCURRENT_REQUESTS,
            'PROB_PAGE_FAILURE': PROB_PAGE_FAILURE,
            'AVG_RESPONSE_TIME_SECONDS': AVG_RESPONSE_TIME_SECONDS,
            'COST_PER_1000_PAGES': COST_PER_1000_PAGES
        }
    }
    
    with open(filename, 'w') as f:
        json.dump(data, f, indent=2)
    
    print(f"Results exported to {filename}")

def run_simulation_with_bursts(total_pages: int, burst_size: int = 50, burst_interval: float = 60.0, track_queue: bool = False) -> SimulationResult:
    env = simpy.Environment()
    api_capacity = simpy.Resource(env, capacity=MAX_CONCURRENT_REQUESTS)
    results = {
        'successful': 0,
        'failed': 0,
        'total_time': 0.0,
        'total_queue_wait': 0.0,
        'retry_count': 0
    }
    
    process_func = scraping_process_with_queue if track_queue else scraping_process
    
    def burst_generator():
        pages_created = 0
        while pages_created < total_pages:
            burst_count = min(burst_size, total_pages - pages_created)
            for _ in range(burst_count):
                env.process(process_func(env, api_capacity, results))
                pages_created += 1
            
            if pages_created < total_pages:
                yield env.timeout(burst_interval)
    
    env.process(burst_generator())
    env.run()
    
    if total_pages == 0:
        return SimulationResult(0, 0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)
    
    total_time_hours = results['total_time'] / 3600.0
    total_cost = (results['successful'] / 1000.0) * COST_PER_1000_PAGES
    avg_response_time = results['total_time'] / total_pages if total_pages > 0 else 0.0
    success_rate = results['successful'] / total_pages if total_pages > 0 else 0.0
    avg_queue_wait = results['total_queue_wait'] / total_pages if total_pages > 0 else 0.0
    
    return SimulationResult(
        total_pages=total_pages,
        successful_pages=results['successful'],
        failed_pages=results['failed'],
        total_time_hours=total_time_hours,
        total_cost=total_cost,
        avg_response_time=avg_response_time,
        success_rate=success_rate,
        avg_queue_wait_time=avg_queue_wait,
        retry_count=results['retry_count']
    )
