"""Pre-execution plugin preparation shared by direct agent tool invocations."""

import logging


logger = logging.getLogger(__name__)


def pre_tool_block_message(agent, function_name, function_args, effective_task_id, tool_call_id, middleware_trace, *, snapshot=None):
    """Plugin pre-tool-call hook verdict: ``(block_message, function_args)``; failures never block."""
    try:
        from nara_cli.plugins import _dispatch_pre_tool_call_hooks
        environment, capabilities = snapshot or (None, None)
        block_message, modified_args = _dispatch_pre_tool_call_hooks(
            function_name, function_args, task_id=effective_task_id or "",
            session_id=getattr(agent, "session_id", "") or "", tool_call_id=tool_call_id or "",
            turn_id=getattr(agent, "_current_turn_id", "") or "",
            api_request_id=getattr(agent, "_current_api_request_id", "") or "",
            middleware_trace=list(middleware_trace),
            execution_environment=environment, execution_capabilities=capabilities,
        )
        return block_message, (modified_args if modified_args is not None else function_args)
    except Exception:
        logger.warning("Pre-tool-call hook dispatch failed", exc_info=True)
        return None, function_args

