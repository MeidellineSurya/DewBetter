"""Pydantic request and response models for the API.

Request models forbid unknown fields, so a typo like "skin_tpye" is a 422 instead of being
silently ignored. Response models are built explicitly from ORM objects in each router.
"""
