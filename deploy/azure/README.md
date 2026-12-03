# Azure deployment (template only)

`main.bicep` is a Container Apps template for the API and UI, PostgreSQL Flexible Server, Azure OpenAI and
managed identity. It was **not deployed or validated against Azure** in this build. Parameters
(`prefix`, `authKeys`, `databaseUrl`, `openAiDeployment`) must be supplied through a secure deployment
pipeline, never committed.
