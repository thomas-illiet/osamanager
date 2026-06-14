APP_MODULE ?= osamanager.main:app
HOST ?= 127.0.0.1
PORT ?= 8000

IMAGE ?= osamanager
TAG ?= latest
CONTAINER ?= osamanager
ENV_FILE ?= .env
KUBE_CONFIG ?= $(HOME)/.kube/config
DOCKER_RUN_ARGS ?=

MSG ?=
REVISION ?= -1
MIGRATION_FILE ?=
MIGRATIONS_VERSION_DIR ?= migrations/versions

DOMAINS := dev quality app docker compose migration
DEV_COMMANDS := help sync
QUALITY_COMMANDS := help lint format test
APP_COMMANDS := help run start
DOCKER_COMMANDS := help build run start stop
COMPOSE_COMMANDS := help up down logs
MIGRATION_COMMANDS := help create update delete delete-file
SUBCOMMAND_TARGETS := sync lint format test run start build stop up down logs create update delete delete-file

PRIMARY_GOAL := $(firstword $(MAKECMDGOALS))
SUBCOMMAND := $(word 2,$(MAKECMDGOALS))
EXTRA_GOALS := $(wordlist 3,999,$(MAKECMDGOALS))

DOCKER_ENV_FILE_ARG := $(shell [ -f "$(ENV_FILE)" ] && printf '%s' '--env-file "$(ENV_FILE)"')
DOCKER_KUBECONFIG_ARGS := $(shell [ -f "$(KUBE_CONFIG)" ] && printf '%s' '-v "$(KUBE_CONFIG):/home/osamanager/.kube/config:ro" -e KUBECONFIG=/home/osamanager/.kube/config')
ENV_FILE_STATUS := $(shell [ -f "$(ENV_FILE)" ] && printf 'found' || printf 'missing')
KUBE_CONFIG_STATUS := $(shell [ -f "$(KUBE_CONFIG)" ] && printf 'found' || printf 'missing')

DOCKER_RUN_CMD = docker run --rm --name $(CONTAINER) -p $(PORT):8000 $(DOCKER_ENV_FILE_ARG) $(DOCKER_KUBECONFIG_ARGS) -e KUBE_CONTEXT -e OSAM_PROJECT_PREFIX -e OSAM_DATABASE_URL -e OSAM_CELERY_BROKER_URL -e OSAM_CELERY_RESULT_BACKEND -e OSAM_CELERY_QUEUE -e OSAM_KUBERNETES_RETRY_ATTEMPTS -e OSAM_KUBERNETES_RETRY_BACKOFF_SECONDS $(DOCKER_RUN_ARGS) $(IMAGE):$(TAG)

.DEFAULT_GOAL := help

.PHONY: help dev quality app docker compose migration
.PHONY: _dev-help _dev-sync
.PHONY: _quality-help _quality-lint _quality-format _quality-test
.PHONY: _app-help _app-run _app-start
.PHONY: _docker-help _docker-build _docker-run _docker-start _docker-stop
.PHONY: _compose-help _compose-up _compose-down _compose-logs
.PHONY: _migration-help _migration-create _migration-update _migration-delete _migration-delete-file

define log_step
	@printf '\n==> %s\n' "$(1)"
endef

define log_value
	@printf '    %-18s %s\n' "$(1)" "$(2)"
endef

define show_command
	@printf '    $$ %s\n' '$(1)'
endef

define dispatch_domain
	@if [ -n "$(EXTRA_GOALS)" ]; then \
		printf '\nERROR: too many arguments for make $(1): %s\n\n' "$(EXTRA_GOALS)"; \
		$(MAKE) --no-print-directory _$(1)-help; \
		exit 2; \
	fi
	@if [ -z "$(filter $(or $(SUBCOMMAND),help),$($(2)_COMMANDS))" ]; then \
		printf '\nERROR: unknown $(1) command: %s\n\n' "$(or $(SUBCOMMAND),help)"; \
		$(MAKE) --no-print-directory _$(1)-help; \
		exit 2; \
	fi
	@$(MAKE) --no-print-directory _$(1)-$(or $(SUBCOMMAND),help)
endef

help:
	@if [ -n "$(filter $(PRIMARY_GOAL),$(DOMAINS))" ]; then \
		:; \
	else \
		printf '%s\n' \
			"OSAManager Makefile" \
			"" \
			"Usage:" \
			"  make <domain> <command> [VARIABLE=value]" \
			"" \
			"Domains:" \
			"  make dev help          Development environment commands" \
			"  make quality help      Format, lint, and test commands" \
			"  make app help          Local application runtime commands" \
			"  make docker help       Docker image/container commands" \
			"  make compose help      Docker Compose commands" \
			"  make migration help    Alembic migration commands" \
			"" \
			"Common commands:" \
			"  make dev sync" \
			"  make quality lint" \
			"  make quality test" \
			"  make app run" \
			"  make docker start" \
			"  make compose up" \
			"  make migration update" \
			"  make migration create MSG=\"add table\""; \
	fi

dev:
	$(call dispatch_domain,dev,DEV)

quality:
	$(call dispatch_domain,quality,QUALITY)

app:
	$(call dispatch_domain,app,APP)

docker:
	$(call dispatch_domain,docker,DOCKER)

compose:
	$(call dispatch_domain,compose,COMPOSE)

migration:
	$(call dispatch_domain,migration,MIGRATION)

_dev-help:
	@printf '%s\n' \
		"Development commands:" \
		"  make dev sync        Install/update Python dependencies with uv"

_dev-sync:
	$(call log_step,Sync Python environment)
	$(call show_command,uv sync --all-groups)
	@uv sync --all-groups

_quality-help:
	@printf '%s\n' \
		"Quality commands:" \
		"  make quality lint     Check formatting, lint rules, and types" \
		"  make quality format   Format code and apply safe lint fixes" \
		"  make quality test     Run the test suite"

_quality-lint:
	$(call log_step,Run quality checks)
	$(call show_command,uv run ruff format --check .)
	@uv run ruff format --check .
	$(call show_command,uv run ruff check .)
	@uv run ruff check .
	$(call show_command,uv run ty check src/)
	@uv run ty check src/

_quality-format:
	$(call log_step,Format Python code)
	$(call show_command,uv run ruff format .)
	@uv run ruff format .
	$(call show_command,uv run ruff check --fix .)
	@uv run ruff check --fix .

_quality-test:
	$(call log_step,Run test suite)
	$(call show_command,uv run pytest)
	@uv run pytest

_app-help:
	@printf '%s\n' \
		"Application commands:" \
		"  make app run          Start locally with uvicorn reload" \
		"  make app start        Alias for make app run" \
		"" \
		"Variables:" \
		"  APP_MODULE=$(APP_MODULE)" \
		"  HOST=$(HOST)" \
		"  PORT=$(PORT)"

_app-run:
	$(call log_step,Start local API)
	$(call log_value,APP_MODULE,$(APP_MODULE))
	$(call log_value,HOST,$(HOST))
	$(call log_value,PORT,$(PORT))
	$(call show_command,uv run uvicorn $(APP_MODULE) --host $(HOST) --port $(PORT) --reload)
	@uv run uvicorn $(APP_MODULE) --host $(HOST) --port $(PORT) --reload

_app-start:
	@$(MAKE) --no-print-directory _app-run

_docker-help:
	@printf '%s\n' \
		"Docker commands:" \
		"  make docker build     Build the Docker image" \
		"  make docker run       Run the Docker container" \
		"  make docker start     Build and run the Docker container" \
		"  make docker stop      Stop the named Docker container" \
		"" \
		"Variables:" \
		"  IMAGE=$(IMAGE)" \
		"  TAG=$(TAG)" \
		"  CONTAINER=$(CONTAINER)" \
		"  PORT=$(PORT)" \
		"  ENV_FILE=$(ENV_FILE) ($(ENV_FILE_STATUS))" \
		"  KUBE_CONFIG=$(KUBE_CONFIG) ($(KUBE_CONFIG_STATUS))"

_docker-build:
	$(call log_step,Build Docker image)
	$(call log_value,IMAGE,$(IMAGE))
	$(call log_value,TAG,$(TAG))
	$(call show_command,docker build -t $(IMAGE):$(TAG) .)
	@docker build -t $(IMAGE):$(TAG) .

_docker-run:
	$(call log_step,Run Docker container)
	$(call log_value,CONTAINER,$(CONTAINER))
	$(call log_value,PORT,$(PORT))
	$(call log_value,ENV_FILE,$(ENV_FILE) ($(ENV_FILE_STATUS)))
	$(call log_value,KUBE_CONFIG,$(KUBE_CONFIG) ($(KUBE_CONFIG_STATUS)))
	$(call show_command,docker rm -f $(CONTAINER) >/dev/null 2>&1 || true)
	@docker rm -f $(CONTAINER) >/dev/null 2>&1 || true
	$(call show_command,$(DOCKER_RUN_CMD))
	@$(DOCKER_RUN_CMD)

_docker-start:
	$(call log_step,Build and start Docker container)
	@$(MAKE) --no-print-directory _docker-build
	@$(MAKE) --no-print-directory _docker-run

_docker-stop:
	$(call log_step,Stop Docker container)
	$(call log_value,CONTAINER,$(CONTAINER))
	$(call show_command,docker rm -f $(CONTAINER))
	@docker rm -f $(CONTAINER)

_compose-help:
	@printf '%s\n' \
		"Docker Compose commands:" \
		"  make compose up       Start PostgreSQL, Redis, API, and worker" \
		"  make compose down     Stop Docker Compose services" \
		"  make compose logs     Follow API, worker, PostgreSQL, and Redis logs"

_compose-up:
	$(call log_step,Start Docker Compose stack)
	$(call show_command,docker compose up --build)
	@docker compose up --build

_compose-down:
	$(call log_step,Stop Docker Compose stack)
	$(call show_command,docker compose down)
	@docker compose down

_compose-logs:
	$(call log_step,Follow Docker Compose logs)
	$(call show_command,docker compose logs -f api worker postgres redis)
	@docker compose logs -f api worker postgres redis

_migration-help:
	@printf '%s\n' \
		"Alembic migration commands:" \
		"  make migration create MSG=\"message\"       Create an autogenerated migration" \
		"  make migration update                     Upgrade the database to head" \
		"  make migration delete [REVISION=-1]       Downgrade the database" \
		"  make migration delete-file MIGRATION_FILE=xxx.py" \
		"                                             Delete one migration file explicitly" \
		"" \
		"Variables:" \
		"  MSG=$(MSG)" \
		"  REVISION=$(REVISION)" \
		"  MIGRATION_FILE=$(MIGRATION_FILE)" \
		"  MIGRATIONS_VERSION_DIR=$(MIGRATIONS_VERSION_DIR)"

_migration-create:
	@if [ -z "$(MSG)" ]; then \
		printf '\nERROR: MSG is required.\n'; \
		printf 'Usage: make migration create MSG="add table"\n'; \
		exit 2; \
	fi
	$(call log_step,Create autogenerated Alembic migration)
	$(call log_value,MSG,$(MSG))
	$(call log_value,DIR,$(MIGRATIONS_VERSION_DIR))
	$(call show_command,mkdir -p $(MIGRATIONS_VERSION_DIR))
	@mkdir -p $(MIGRATIONS_VERSION_DIR)
	$(call show_command,uv run alembic revision --autogenerate -m "$(MSG)")
	@uv run alembic revision --autogenerate -m "$(MSG)"

_migration-update:
	$(call log_step,Upgrade database schema)
	$(call show_command,uv run alembic upgrade head)
	@uv run alembic upgrade head

_migration-delete:
	$(call log_step,Downgrade database schema)
	$(call log_value,REVISION,$(REVISION))
	$(call show_command,uv run alembic downgrade $(REVISION))
	@uv run alembic downgrade $(REVISION)

_migration-delete-file:
	@if [ -z "$(MIGRATION_FILE)" ]; then \
		printf '\nERROR: MIGRATION_FILE is required.\n'; \
		printf 'Usage: make migration delete-file MIGRATION_FILE=xxx.py\n'; \
		exit 2; \
	fi
	@case "$(MIGRATION_FILE)" in \
		*/*|*..*) printf '\nERROR: MIGRATION_FILE must be a filename inside $(MIGRATIONS_VERSION_DIR).\n'; exit 2 ;; \
		*.py) : ;; \
		*) printf '\nERROR: MIGRATION_FILE must be a simple .py filename.\n'; exit 2 ;; \
	esac
	@if [ ! -f "$(MIGRATIONS_VERSION_DIR)/$(MIGRATION_FILE)" ]; then \
		printf '\nERROR: migration file not found: %s/%s\n' "$(MIGRATIONS_VERSION_DIR)" "$(MIGRATION_FILE)"; \
		exit 2; \
	fi
	$(call log_step,Delete Alembic migration file)
	$(call log_value,FILE,$(MIGRATIONS_VERSION_DIR)/$(MIGRATION_FILE))
	$(call show_command,rm "$(MIGRATIONS_VERSION_DIR)/$(MIGRATION_FILE)")
	@rm "$(MIGRATIONS_VERSION_DIR)/$(MIGRATION_FILE)"

%:
	@if [ -n "$(filter $(PRIMARY_GOAL),$(DOMAINS))" ] && [ -n "$(filter $@,$(SUBCOMMAND_TARGETS))" ]; then \
		:; \
	else \
		printf '\nERROR: unknown make target "%s".\n\n' "$@"; \
		$(MAKE) --no-print-directory help; \
		exit 2; \
	fi
