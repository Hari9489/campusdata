# Design file - CampusData Capstone Project

**Members:** Harinesh Muthu Kumar. **File version / commit:** v1.0.0 / Initial design release.
**Review date:** 2026-11-17. **Reviewer:** Self-reviewed.

---

## 1. Need and users

- **Observed problem:** Campus facilities need a reliable way to ingest, validate, and monitor indoor environmental measurements (such as CO₂ levels, temperature, and humidity) from CSV uploads to ensure healthy and safe building conditions.
- **Expected result for the client:** Building managers can easily create datasets, upload room measurement CSV files asynchronously, monitor ingestion statuses and rejection logs, and view summary indicators without data corruption or duplication.
- **Mandatory scope kept:** Implementing asynchronous background CSV worker processing, dataset management, ingestion status tracking, uniqueness constraints for idempotency, and explicit error handling as outlined in the contract.
- **Exclusions and possible extensions:** Real-time IoT MQTT streaming sensors and multi-tenant authentication are excluded from this initial version; authentication is simulated via unauthenticated owner declaration.

### 5-Sentence Summary & Scenario
1. **User:** A campus facilities coordinator managing building air quality data.
2. **Problem:** Manual tracking of CSV measurements leads to duplicate entries, bad formatting, and system blocks during large file uploads.
3. **Main action:** The user creates a dataset and uploads a CSV measurement file asynchronously, receiving an immediate 202 response.
4. **Durable data:** Datasets, ingestion tracking metadata, and individual room measurements are safely persisted in a PostgreSQL database.
5. **Limit of the prototype:** The system processes batch CSV uploads via a background worker rather than high-frequency real-time stream ingestion.

- **Demo Journey:** The user navigates to the web interface, creates a dataset named "Building-A-Oct2026", uploads `room-measurements-2026-10-05.csv`, checks that the status transitions from `pending` to `succeeded`, and views the calculated room averages.
- **Error Case:** The user uploads `invalid-header.csv`, the background worker catches the schema mismatch, and the ingestion status updates to `failed` with the rejection reason logged.
- **Authentication Note:** The declared owner string is supplied directly by the client and is not backed by an authenticated user account service.

---

## 2. Backlog and acceptance criteria

| ID | As a… I want… so that… | Priority | Given / When / Then | Owner | Test/evidence |
|---|---|---|---|---|---|
| **US01** | As a user, I want to create a dataset, so that I can group related measurements. | High | **Given** a unique dataset name<br>**When** I submit the creation form<br>**Then** the dataset is created and returns 201 Created. | Harinesh | `tests/test_api.py::test_create_dataset` |
| **US02** | As a user, I want to list all datasets, so that I can find existing collections. | High | **Given** existing datasets in the database<br>**When** I request the datasets list<br>**Then** I receive a JSON array of datasets. | Harinesh | `tests/test_api.py::test_list_datasets` |
| **US03** | As a user, I want to delete a dataset and its measurements, so that I can clean up obsolete data. | Medium | **Given** an existing dataset ID<br>**When** I send a DELETE request<br>**Then** the dataset is removed and returns 204 No Content. | Harinesh | `tests/test_api.py::test_delete_dataset` |
| **US04** | As a user, I want to upload a CSV file asynchronously, so that large files do not block the HTTP connection. | High | **Given** a valid CSV file<br>**When** I POST to the upload endpoint<br>**Then** it returns 202 Accepted with an ingestion ID. | Harinesh | `tests/test_api.py::test_upload_csv` |
| **US05** | As a user, I want the system to reject files with invalid headers, so that data integrity is maintained. | High | **Given** a CSV file with missing headers<br>**When** the background worker processes it<br>**Then** the ingestion status becomes `failed` with `Invalid header`. | Harinesh | `tests/test_worker.py::test_invalid_header` |
| **US06** | As a user, I want ingestion to handle row errors gracefully, so that valid rows are accepted while bad rows are logged. | Medium | **Given** a CSV file with malformed rows<br>**When** processed by the worker<br>**Then** valid rows are accepted and invalid rows are counted as rejected. | Harinesh | `tests/test_worker.py::test_mixed_errors` |
| **US07** | As a user, I want ingestion to be idempotent, so that uploading the same file twice does not create duplicate measurements. | High | **Given** a successfully ingested file<br>**When** I upload the exact same file again<br>**Then** new measurements show 0 accepted and duplicates are reported correctly. | Harinesh | `tests/test_worker.py::test_idempotent_ingestion` |

---

## 3. Mockups and interactions

- **Main Screen:** Displays the list of datasets with metadata (ID, name, owner, creation date) and an action button to "Create Dataset" or "View Details".
- **Single Dataset View:** Shows dataset summary metrics, an upload dropzone for CSV files, a live table of ingestions with their status (`pending`, `succeeded`, `failed`), and accepted/rejected row counts.
- **States Documented:**
  - *Empty:* Shows "No datasets found. Create your first dataset below."
  - *Loading:* Spinner animation overlaid on the dataset table during API fetch requests.
  - *Success:* Green badge indicating `succeeded` with exact accepted row counts.
  - *Error:* Red alert banner displaying validation or server error messages.
- **Keyboard Journey:** Users can tab through form inputs and buttons, activate buttons using `Enter` or `Space`, and close modal dialogs using `Escape`.
- **Form Behaviors:** Form input fields retain user text after validation failures for easy correction; deletion actions prompt a confirmation modal; cancelling an action discards state changes without triggering API requests.

---

## 4. Architecture and flows

- **Components:** FastAPI REST API backend, background worker process, Nginx reverse proxy frontend, and PostgreSQL relational database.
- **Creation Sequence:** Client POSTs dataset -> API validates and writes to PostgreSQL -> Client POSTs CSV upload -> API stores file reference, creates ingestion record with status `pending`, and returns 202 -> Background worker picks up task, processes CSV, and updates ingestion/measurement tables.
- **Refused Transition & Rollback:** If a database transaction constraint fails during batch measurement insertion, SQLAlchemy triggers a transaction `ROLLBACK`, marking the ingestion record as `failed` and preventing partial corrupted writes.

| Context | User entry point | API access | Database access from the API | Storage location |
|---|---|---|---|---|
| Development | `http://localhost:8000` | `http://127.0.0.1:8000` | `postgresql+psycopg://...` | Local `.venv` & Docker volume |
| Compose | `http://localhost` | `http://api:8000` | `postgresql://db:5432/campus` | Docker named volume `postgres_data` |
| **k3d** | Ingress NodePort | Cluster IP Service | Kubernetes PostgreSQL Service | Persistent Volume Claim (PVC) |
| AWS/K3s | ALB Ingress | Internal LoadBalancer | RDS PostgreSQL Instance | AWS EBS Volume |

---

## 5. Data and contract

### Data Dictionary
1. **`DATASET` Table:** `id` (UUID, PK), `name` (String, Unique), `owner` (String), `created_at` (Timestamp, Default: `NOW()`).
2. **`INGESTION` Table:** `id` (UUID, PK), `dataset_id` (UUID, FK -> DATASET.id), `status` (String: `pending`, `succeeded`, `failed`), `accepted_rows` (Integer, Default: 0), `rejected_rows` (Integer, Default: 0), `error_message` (String, Nullable), `created_at` (Timestamp).
3. **`MEASUREMENT` Table:** `id` (UUID, PK), `dataset_id` (UUID, FK -> DATASET.id), `room` (String), `co2` (Integer), `temperature` (Float), `humidity` (Float), `timestamp` (Timestamp), **SQL Unique Constraint**: `(dataset_id, room, timestamp)` ensuring ingestion idempotency. UUIDs are generated via Python `uuid4`, and timestamps use database server defaults.

### HTTP Routes & Contract
- `POST /api/datasets`: Creates a new dataset.
- `GET /api/datasets`: Lists all datasets.
- `POST /api/datasets/{id}/ingestions`: Accepts CSV file upload (**202 Accepted**).
- `GET /api/ingestions/{id}`: Returns ingestion status and metrics.
- **Error Codes:** `404 Not Found` (resource missing), `409 Conflict` (duplicate dataset name or unique constraint violation), `413 Payload Too Large` (file exceeds size limit), `415 Unsupported Media Type` (non-CSV file), `422 Unprocessable Entity` (validation error), `503 Service Unavailable` (database unreachable). Unexpected errors return `500 Internal Server Error` logged safely without exposing stack traces.

---

## 6. Code layout and transactions

| Module | Responsibility | Dependencies | Important invariant/comment | Associated test |
|---|---|---|---|---|
| `api/app/routers/datasets.py` | Dataset CRUD endpoints | FastAPI, SQLAlchemy session | Dataset names must be unique | `tests/test_api.py` |
| `api/app/services/ingestion.py` | CSV parsing and background worker logic | Pandas/CSV reader, DB session | Idempotency enforced via unique database constraints | `tests/test_worker.py` |
| `api/app/models.py` | ORM table definitions | SQLAlchemy declarative base | Foreign key cascade deletion on datasets | `tests/test_models.py` |

- **Transaction Management:** We use one session per request to separate users' transactions. The dependency closes the session even if an error is raised. We check that ingestion is idempotent by uploading the same file again and then reading the number of measurements.
- **Schema Evolution:** `create_all` is used for initial bootstrapping; Alembic migrations manage subsequent schema updates.

---

## 7. Argued decisions

| Decision | Option kept | Alternative studied | Concrete reason | Consequence/limit | Evidence or reference |
|---|---|---|---|---|---|
| Database Engine | PostgreSQL 17 | SQLite | Production parity across local Docker and Kubernetes environments | Higher resource overhead locally | `compose.dev.yaml` |
| Async Worker | Background Worker Queue | Synchronous file processing | Prevents HTTP timeout blocking on large CSV uploads | Requires job state polling by client | `api/app/services/ingestion.py` |
| Unique Constraint | Composite `(dataset_id, room, timestamp)` | Application-level deduplication | Relies on database engine for guaranteed idempotency | Strict schema enforcement | `api/app/models.py` |

---

## 8. Risks and measures

| Risk | User effect | Detection | Planned measure | Remaining limit |
|---|---|---|---|---|
| API failure | Service unavailable response | HTTP 5xx monitoring / health probes | Automatic container restart policies in Compose/K8s | Temporary unavailability during restarts |
| Database failure | Data read/write errors | Health endpoint `/health/ready` check failure | Persistent volume storage & managed RDS failover | Recovery time objective (RTO) delay |
| Loss of the node | Container instance termination | Kubernetes pod status monitoring | Multi-replica deployments and PVC persistence | Data sync lag across replicas |
| Exposed **secret** | Security breach / credential leak | Git pre-commit hooks & Trufflehog scanning | Environment variables via `.env` and k8s secrets | Human error in manual config |
| Forgotten cloud resource | Unexpected cloud billing charges | Cloud provider billing alerts & Terraform state | Infrastructure as Code (IaC) teardown scripts | Manual cleanup oversight |

---

## 9. Cross review

- **Reviewers:** Harinesh Muthu Kumar.
- **Ambiguities Found and Fixed:** Clarified that duplicate measurement detection during CSV ingestion must rely on database-level unique constraints rather than memory checks to ensure worker scalability.
- **Implementation Differences:** Initial design assumed synchronous upload processing; final implementation adopted asynchronous `202 Accepted` queue handling to meet performance criteria for large datasets.
- **Unresolved Questions:** Evaluating whether to add Redis caching for high-frequency dataset queries in future production iterations.