"""v2_2: v2 plus a false-alarm checklist from the Saleor and Fineract field test.

The six rules come only from the hand-checked false alarms on Saleor and Fineract PRs. The
Keycloak PRs are the held-out check and were not used to write them.
"""

from reviewer.configs import ReviewConfig

CONFIG = ReviewConfig(name="v2_2", prompt="v2_2", temperature=0.0, max_retries=2)
