"""
Record (or replace) the quality baseline used by drift_detector.py.

Run this only when ShopBot is behaving well, then commit drift_baseline.json:
    python record_baseline.py
"""

from drift_detector import record_baseline

if __name__ == "__main__":
    record_baseline()
