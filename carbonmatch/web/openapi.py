"""OpenAPI 3.0 specification and Swagger UI HTML for CarbonMatchAI Flask API."""

from __future__ import annotations

from typing import Any

OPENAPI_SPEC: dict[str, Any] = {
    "openapi": "3.0.3",
    "info": {
        "title": "CarbonMatchAI API",
        "version": "1.0.0",
        "description": (
            "Interactive API documentation for CarbonMatchAI workspaces, "
            "assessments, review queue, and EPD management."
        ),
    },
    "servers": [{"url": "/"}],
    "tags": [
        {"name": "Workspaces"},
        {"name": "Assessment"},
        {"name": "Reviews"},
        {"name": "EPDs"},
        {"name": "EPD Refresh"},
        {"name": "Exports & History"},
    ],
    "paths": {
        "/api/workspaces": {
            "get": {
                "tags": ["Workspaces"],
                "summary": "List all workspaces",
                "responses": {"200": {"description": "List of workspaces"}},
            },
            "post": {
                "tags": ["Workspaces"],
                "summary": "Create a new workspace",
                "responses": {"201": {"description": "Created workspace payload"}},
            },
        },
        "/api/workspaces/{workspace_id}": {
            "get": {
                "tags": ["Workspaces"],
                "summary": "Get workspace details, validation summary, material counts, and review queue",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "200": {"description": "Workspace payload"},
                    "404": {"description": "Workspace not found"},
                },
            },
            "patch": {
                "tags": ["Workspaces"],
                "summary": "Rename a workspace",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["name"],
                                "properties": {"name": {"type": "string"}},
                            },
                            "example": {"name": "FZK Haus - Test Run"},
                        }
                    },
                },
                "responses": {
                    "200": {"description": "Updated workspace payload"},
                    "400": {"description": "Workspace name is required"},
                    "404": {"description": "Workspace not found"},
                },
            },
            "delete": {
                "tags": ["Workspaces"],
                "summary": "Delete a workspace",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "200": {"description": "Deleted"},
                    "404": {"description": "Workspace not found"},
                    "409": {"description": "Assessment is currently running"},
                },
            },
        },
        "/api/workspaces/{workspace_id}/ifc": {
            "post": {
                "tags": ["Workspaces"],
                "summary": "Upload an IFC file to a workspace",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "multipart/form-data": {
                            "schema": {
                                "type": "object",
                                "required": ["file"],
                                "properties": {
                                    "file": {"type": "string", "format": "binary"}
                                },
                            }
                        }
                    },
                },
                "responses": {
                    "200": {"description": "Updated workspace payload"},
                    "400": {"description": "Invalid or missing IFC file"},
                    "404": {"description": "Workspace not found"},
                },
            }
        },
        "/api/workspaces/{workspace_id}/assess": {
            "post": {
                "tags": ["Assessment"],
                "summary": "Start a background assessment",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "202": {"description": "Assessment started"},
                    "400": {"description": "No IFC file uploaded"},
                    "404": {"description": "Workspace not found"},
                    "409": {"description": "Assessment already running"},
                },
            }
        },
        "/api/workspaces/{workspace_id}/assess/pause": {
            "post": {
                "tags": ["Assessment"],
                "summary": "Pause a running assessment",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "200": {"description": "Assessment paused"},
                    "409": {"description": "Cannot pause in current state"},
                },
            }
        },
        "/api/workspaces/{workspace_id}/assess/resume": {
            "post": {
                "tags": ["Assessment"],
                "summary": "Resume a paused assessment",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "200": {"description": "Assessment resumed"},
                    "409": {"description": "Cannot resume in current state"},
                },
            }
        },
        "/api/workspaces/{workspace_id}/assess/stop": {
            "post": {
                "tags": ["Assessment"],
                "summary": "Stop a running or paused assessment",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "200": {"description": "Assessment stop requested"},
                    "409": {"description": "Cannot stop in current state"},
                },
            }
        },
        "/api/workspaces/{workspace_id}/status": {
            "get": {
                "tags": ["Assessment"],
                "summary": "Get live assessment status and progress events",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "200": {"description": "Status payload"},
                    "404": {"description": "Workspace not found"},
                },
            }
        },
        "/api/workspaces/{workspace_id}/reviews": {
            "get": {
                "tags": ["Reviews"],
                "summary": "Get review queue with optional unsaved-first ordering and unsaved-only filter",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                    {
                        "name": "unsaved_first",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "boolean", "default": True},
                    },
                    {
                        "name": "unsaved_only",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "boolean", "default": False},
                    },
                ],
                "responses": {
                    "200": {"description": "Filtered/ordered review queue"},
                    "404": {"description": "Workspace not found"},
                },
            },
            "post": {
                "tags": ["Reviews"],
                "summary": "Save a review decision (material_class, analogue_epds, manual_factor, or approve_proxy)",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {"type": "object"},
                            "examples": {
                                "material_class": {
                                    "value": {
                                        "key": "material_class:1pPHnf7cXCpPsNEnQf8_6B#0",
                                        "kind": "material_class",
                                        "value": "timber",
                                    }
                                },
                                "analogue_epds": {
                                    "value": {
                                        "key": "analogue_epds:20bTaetQDApP5w8egFxj13#0",
                                        "kind": "analogue_epds",
                                        "selected": ["2bd4c91f-16e5-4e01-b8b5-0c01aac363ce"],
                                    }
                                },
                                "manual_factor": {
                                    "value": {
                                        "key": "manual_factor:3rPX_Juz59peXXY6wDJl18#0",
                                        "kind": "manual_factor",
                                        "value": 240.5,
                                        "unit": "m3",
                                        "source": "Local supplier EPD",
                                    }
                                },
                                "approve_proxy": {
                                    "value": {
                                        "action": "approve_proxy",
                                        "target": "ELEMENT_GUID#0",
                                    }
                                },
                            },
                        }
                    },
                },
                "responses": {
                    "200": {"description": "Updated workspace payload"},
                    "400": {"description": "Invalid review decision"},
                    "404": {"description": "Workspace not found"},
                },
            },
        },
        "/api/epds": {
            "get": {
                "tags": ["EPDs"],
                "summary": "List stored EPD corpora and records",
                "responses": {"200": {"description": "EPD corpora and records"}},
            },
            "post": {
                "tags": ["EPDs"],
                "summary": "Add a new EPD record",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {"type": "object"},
                            "example": {
                                "epd_id": "MANUAL-EPD-001",
                                "name": "Structural Concrete C30/37 (Manual)",
                                "material_class": "concrete_c30_37",
                                "tier_type": "product_specific",
                                "pcr": "EN 15804+A2",
                                "declared_unit": "m3",
                                "modules": ["A1", "A2", "A3"],
                                "gwp_total": 265.0,
                                "valid_until": "2030-12-31",
                                "country": "DE",
                                "source": "Manual Entry",
                            },
                        }
                    },
                },
                "responses": {
                    "201": {"description": "EPD created"},
                    "400": {"description": "Invalid EPD payload"},
                    "409": {"description": "Duplicate EPD ID"},
                },
            },
        },
        "/api/epds/{epd_id}": {
            "patch": {
                "tags": ["EPDs"],
                "summary": "Update fields on an existing EPD record",
                "parameters": [
                    {
                        "name": "epd_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                    {
                        "name": "corpus_hash",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string"},
                    },
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {"type": "object"},
                            "example": {
                                "gwp_total": 280.5,
                                "name": "Structural Concrete C30/37 (Updated)",
                            },
                        }
                    },
                },
                "responses": {
                    "200": {"description": "EPD updated"},
                    "400": {"description": "Invalid update"},
                    "404": {"description": "EPD not found"},
                },
            },
            "put": {
                "tags": ["EPDs"],
                "summary": "Update an existing EPD record (PUT alias)",
                "parameters": [
                    {
                        "name": "epd_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                    {
                        "name": "corpus_hash",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string"},
                    },
                ],
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {"type": "object"}}},
                },
                "responses": {
                    "200": {"description": "EPD updated"},
                    "400": {"description": "Invalid update"},
                    "404": {"description": "EPD not found"},
                },
            },
            "delete": {
                "tags": ["EPDs"],
                "summary": "Delete an EPD record",
                "parameters": [
                    {
                        "name": "epd_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                    {
                        "name": "corpus_hash",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string"},
                    },
                ],
                "responses": {
                    "200": {"description": "EPD deleted"},
                    "404": {"description": "EPD not found"},
                },
            },
        },
        "/api/epds/refresh/start": {
            "post": {
                "tags": ["EPD Refresh"],
                "summary": "Start background live EPD loading (or resume if paused)",
                "requestBody": {
                    "required": False,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {"workspace_id": {"type": "string"}},
                            },
                            "example": {"workspace_id": ""},
                        }
                    },
                },
                "responses": {
                    "200": {"description": "Resumed"},
                    "202": {"description": "Started in background"},
                    "409": {"description": "Already running"},
                },
            }
        },
        "/api/epds/refresh/pause": {
            "post": {
                "tags": ["EPD Refresh"],
                "summary": "Pause background live EPD loading",
                "responses": {
                    "200": {"description": "Paused"},
                    "409": {"description": "Cannot pause in current state"},
                },
            }
        },
        "/api/epds/refresh/resume": {
            "post": {
                "tags": ["EPD Refresh"],
                "summary": "Resume paused live EPD loading",
                "responses": {
                    "200": {"description": "Resumed"},
                    "409": {"description": "Cannot resume in current state"},
                },
            }
        },
        "/api/epds/refresh/stop": {
            "post": {
                "tags": ["EPD Refresh"],
                "summary": "Stop background live EPD loading",
                "responses": {
                    "200": {"description": "Stop requested"},
                    "409": {"description": "Cannot stop in current state"},
                },
            }
        },
        "/api/epds/loading": {
            "get": {
                "tags": ["EPD Refresh"],
                "summary": "Get live EPD loading status and progress",
                "responses": {"200": {"description": "Current EPD loading status"}},
            }
        },
        "/api/workspaces/{workspace_id}/runs": {
            "get": {
                "tags": ["Exports & History"],
                "summary": "List assessment runs for a workspace",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "200": {"description": "List of runs"},
                    "404": {"description": "Workspace not found"},
                },
            }
        },
        "/api/workspaces/{workspace_id}/runs/{run_id}": {
            "get": {
                "tags": ["Exports & History"],
                "summary": "Get details for a specific assessment run",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                    {
                        "name": "run_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                ],
                "responses": {
                    "200": {"description": "Run details"},
                    "404": {"description": "Run not found"},
                },
            }
        },
        "/api/workspaces/{workspace_id}/export/json": {
            "get": {
                "tags": ["Exports & History"],
                "summary": "Download latest assessment report as JSON",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "200": {"description": "JSON report"},
                    "404": {"description": "No summary available"},
                },
            }
        },
        "/api/workspaces/{workspace_id}/export/csv": {
            "get": {
                "tags": ["Exports & History"],
                "summary": "Download latest assessment portions as CSV",
                "parameters": [
                    {
                        "name": "workspace_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "200": {"description": "CSV report"},
                    "404": {"description": "No summary available"},
                },
            }
        },
    },
}

SWAGGER_UI_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>CarbonMatchAI — Swagger UI</title>
    <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
  </head>
  <body>
    <div id="swagger-ui"></div>
    <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
    <script>
      window.onload = () => {
        window.ui = SwaggerUIBundle({
          url: "/api/openapi.json",
          dom_id: "#swagger-ui",
          deepLinking: true,
          displayRequestDuration: true,
        });
      };
    </script>
  </body>
</html>
"""
