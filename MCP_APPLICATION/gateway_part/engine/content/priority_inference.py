# In the main orchestration flow (e.g., Chief Agent)
raw_plan = plan_builder.build_plan(intent, context_graph)

# Prepare context for the CPIE
inference_context = {
    "emergency_severity": session_context.emergency_severity,
    "provider_health": registry.get_provider_health_status(),
    "cached_capabilities": session_context.completed_capabilities,
    "dependency_graph": raw_plan.get_dependency_map() # Helper to find what depends on what
}

# Infer priorities
prioritized_plan = priority_inference_engine.infer_priorities(raw_plan, inference_context)