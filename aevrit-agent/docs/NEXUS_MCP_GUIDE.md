# NEXUS bundled MCP reference

In Studio's Nexus Tools page, choose **Probe and register reference server**. A fixed bundled stdio process is initialized and its `echo_public` schema displayed; the process closes after the probe. The registered **Reference echo** tool accepts a short public test string, launches a fresh one-shot process, and displays the response and activity. Disable/re-enable controls use the existing tool state. PRIME accepts a narrow `echo public …` routine after registration.

This is one fixed local reference server, not general MCP management. There is no persistent connection, configuration of executable/arguments, arbitrary server onboarding, streamable HTTP, lifecycle monitor or Hermes synchronization. A disabled existing registration is not automatically re-enabled by a probe. SDK environment inheritance and lack of OS sandboxing are described in `NEXUS_SECURITY_MODEL.md`.
