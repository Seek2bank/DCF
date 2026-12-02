"""Independent artifact, environment and evidence-based trajectory verification."""
import os

# Numerical/agentic grading does not require a remote pricing metadata refresh.
os.environ.setdefault('LITELLM_LOCAL_MODEL_COST_MAP','True')
