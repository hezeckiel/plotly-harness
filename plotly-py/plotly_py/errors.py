class GraphError(ValueError):
    """Invalid chart request. The message is written for the calling agent: it says what is
    wrong and what the valid options are, so the agent can fix the spec and retry.
    (With Pydantic AI, wrap as `raise ModelRetry(str(e))`.)"""
