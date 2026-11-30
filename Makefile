# Deployment helpers. Set PODCAST_HOST (the box's address), e.g.
#   make sync PODCAST_HOST=box.example.com
PODCAST_HOST ?=
BOX_USER ?= ubuntu
SSH_KEY ?= ~/.ssh/podcast.pem
BOX = $(BOX_USER)@$(or $(PODCAST_HOST),$(error set PODCAST_HOST=<address of the box>))
SSH_OPTS = -i $(SSH_KEY) -o StrictHostKeyChecking=accept-new
SSH = ssh $(SSH_OPTS) $(BOX)

.PHONY: test lint format sync deploy ssh tunnel

test:
	uv run pytest -q

lint:
	uv run ruff check
	uv run ruff format --check

format:
	uv run ruff format

# Copy the working tree to the box (no git remote needed), then reinstall deps.
sync:
	rsync -az --delete -e "ssh $(SSH_OPTS)" \
	  --exclude .venv --exclude data --exclude browser-profile --exclude .git \
	  --exclude .env --exclude config.local.yaml ./ $(BOX):podcast/
	$(SSH) 'cd podcast && { test ! -x ~/.local/bin/uv || ~/.local/bin/uv sync --locked --no-dev; }'

deploy: sync
	$(SSH) 'sudo cp podcast/deploy/podcast.service podcast/deploy/podcast.timer /etc/systemd/system/ && sudo systemctl daemon-reload'

ssh:
	$(SSH)

tunnel:
	ssh $(SSH_OPTS) -L 6080:localhost:6080 $(BOX)
