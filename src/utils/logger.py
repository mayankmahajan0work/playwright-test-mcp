"""
Logging utility for workflow debugging and monitoring
"""

import logging
import os
from datetime import datetime
from pathlib import Path


def setup_logger(name: str = "workflow", log_dir: str = "logs", level: int = logging.DEBUG) -> logging.Logger:
    """
    Setup logger with file and console handlers
    
    Args:
        name: Logger name
        log_dir: Directory to store log files
        level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
    
    Returns:
        Configured logger instance
    """
    # Create logs directory
    log_path = Path(log_dir)
    log_path.mkdir(exist_ok=True)
    
    # Create logger
    logger = logging.getLogger(name)
    logger.setLevel(level)
    
    # Clear existing handlers to avoid duplicates
    if logger.handlers:
        logger.handlers.clear()
    
    # Create formatters
    detailed_formatter = logging.Formatter(
        '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    simple_formatter = logging.Formatter(
        '%(levelname)s: %(message)s'
    )
    
    # File handler - detailed logs with timestamp
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    file_handler = logging.FileHandler(
        log_path / f"workflow_{timestamp}.log",
        encoding='utf-8'
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(detailed_formatter)
    
    # Console handler - simpler format
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(simple_formatter)
    
    # Add handlers
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    
    # Log the start
    logger.info("="*60)
    logger.info(f"Logger initialized: {name}")
    logger.info(f"Log file: workflow_{timestamp}.log")
    logger.info("="*60)
    
    return logger


# Create default logger instance
workflow_logger = setup_logger()


def log_step(step_name: str, details: dict = None):
    """Log a workflow step with optional details"""
    workflow_logger.info(f"\n{'='*60}")
    workflow_logger.info(f"STEP: {step_name}")
    if details:
        for key, value in details.items():
            workflow_logger.info(f"  {key}: {value}")
    workflow_logger.info(f"{'='*60}\n")


def log_state(state: dict, label: str = "State"):
    """Log workflow state information"""
    workflow_logger.debug(f"\n--- {label} ---")
    workflow_logger.debug(f"  Type: {type(state)}")
    
    if isinstance(state, dict):
        workflow_logger.debug(f"  Keys: {list(state.keys())}")
        workflow_logger.debug(f"  Current Step: {state.get('current_step', 'N/A')}")
        workflow_logger.debug(f"  Has test_plan_markdown: {bool(state.get('test_plan_markdown'))}")
        workflow_logger.debug(f"  Has parsed_scenarios: {bool(state.get('parsed_scenarios'))}")
        workflow_logger.debug(f"  Has test_data_files: {bool(state.get('test_data_files'))}")
        workflow_logger.debug(f"  Has execution_reports: {bool(state.get('execution_reports'))}")
        workflow_logger.debug(f"  Has results_summary: {bool(state.get('results_summary'))}")
        workflow_logger.debug(f"  Has generated_tests: {bool(state.get('generated_tests'))}")
    workflow_logger.debug(f"--- End {label} ---\n")


def log_error(error: Exception, context: str = ""):
    """Log an error with context"""
    import traceback
    workflow_logger.error(f"\n{'!'*60}")
    workflow_logger.error(f"ERROR in {context}")
    workflow_logger.error(f"  Type: {type(error).__name__}")
    workflow_logger.error(f"  Message: {str(error)}")
    workflow_logger.error(f"  Traceback:")
    for line in traceback.format_exc().split('\n'):
        if line.strip():
            workflow_logger.error(f"    {line}")
    workflow_logger.error(f"{'!'*60}\n")
