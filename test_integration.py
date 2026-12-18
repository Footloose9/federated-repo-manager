
#!/usr/bin/env python3
"""Integration test module."""

def process_data(data: list) -> dict:
    """Process a list of data."""
    return {"count": len(data), "items": data}

class DataProcessor:
    """Processes data efficiently."""
    
    def __init__(self):
        self.cache = {}
    
    def transform(self, x: int) -> int:
        """Transform a value."""
        return x * 2

# Module constant
MAX_ITEMS = 100
