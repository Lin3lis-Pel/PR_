"""rules_v1: the rules-only baseline (reviewer/rules.py). No model call, no cost.

Run it with any model setting: the runner records the model as none/rules.
"""

from reviewer.configs import ReviewConfig

CONFIG = ReviewConfig(name="rules_v1", prompt="none", pipeline="rules", max_retries=0)
