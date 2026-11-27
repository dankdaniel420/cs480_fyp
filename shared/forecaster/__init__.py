"""Streaming inference for the critical-state telemetry forecaster.

Loads a trained ``critical_state_forecaster.joblib`` bundle, keeps a rolling
15-minute buffer per host, and scores new rows with the pipeline in
``ml/hist-grad-classifier/forecasting.py`` itself (imported as ``forecasting``),
so production scoring matches offline ``predict.py`` exactly.
"""
