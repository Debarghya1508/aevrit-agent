# NEXUS plugin manifest — validation only

Operational follow-up status: persistent plugin registration, configuration, review, activation and version management are still unimplemented. No valid manifest grants execution rights.

`backend/nexus/manifest.py` describes a Pydantic manifest with plugin ID, name, author, semantic-style version, description, declared tools, dependencies, configuration schema, requested permissions and data access. Each tool declares its ID, description, input/output schema objects, side-effect category and requested permissions. Duplicate tool IDs and unknown fields are rejected. This is structural validation only: nested schema validity, dependency resolution and security review are not implemented.

There is no manifest import UI, persistence, installation, update, uninstall, activation, permission grant or third-party code execution. A valid manifest is not an approval and gives no access. Do not execute installation scripts or launch unreviewed server commands. Process isolation and an authenticated approval/identity boundary must be designed and tested before plugin activation.
