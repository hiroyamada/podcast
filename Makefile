# Deployment helpers. Set PODCAST_HOST (the box's address) and PODCAST_BUCKET (S3 bucket) in the
# environment or on the command line, e.g.
#   make setup-box PODCAST_HOST=box.example.com PODCAST_BUCKET=my-podcast-bucket
PODCAST_HOST ?=
PODCAST_BUCKET ?=
SITE ?= economist
BOX_USER ?= ubuntu
SSH_KEY ?= ~/.ssh/podcast.pem
REPO ?= $(shell gh repo view --json nameWithOwner -q .nameWithOwner)
BOX = $(BOX_USER)@$(or $(PODCAST_HOST),$(error set PODCAST_HOST=<address of the box>))
SSH_OPTS = -i $(SSH_KEY) -o StrictHostKeyChecking=accept-new
SSH = ssh $(SSH_OPTS) $(BOX)

.PHONY: test lint format ssh setup-box login logs

test:
	uv run pytest -q

lint:
	uv run ruff check
	uv run ruff format --check

format:
	uv run ruff format

ssh:
	$(SSH)

# Set up or repair the box (packages, podcast user, AppArmor, GitHub Actions runner, trigger timers).
setup-box:
	scp $(SSH_OPTS) deploy/setup-box.sh deploy/trigger.py $(BOX):
	$(SSH) "REPO=$(REPO) PODCAST_BUCKET=$(or $(PODCAST_BUCKET),$(error set PODCAST_BUCKET=<S3 bucket>)) ./setup-box.sh $$(gh api -X POST repos/$(REPO)/actions/runners/registration-token -q .token)"

# Renew the Economist login: then open http://localhost:6080/vnc.html and press Enter here.
login:
	scp $(SSH_OPTS) deploy/novnc-login.sh $(BOX):
	ssh -t -L 6080:localhost:6080 $(SSH_OPTS) $(BOX) ./novnc-login.sh $(SITE)

# The runner's own log (job logs are on GitHub, under Actions).
logs:
	$(SSH) 'sudo journalctl -u "actions.runner.*" -n 100 --no-pager'
