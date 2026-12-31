BLOOD ?= $(HOME)/.blood/bin/blood
PREFIX ?= $(HOME)/.local
IMAGE ?= localhost/opp-release
BLOOD_PKG_CACHE ?= $(HOME)/.cache/blood/v1/pkgs
export BLOOD_PKG_CACHE
PODMAN = podman run --rm --security-opt label=disable -v "$(CURDIR):/work" -v "$(BLOOD_PKG_CACHE):/pkgs:ro" -e BLOOD_PKG_CACHE=/pkgs -v "$(HOME)/.blood/default:/blood:ro" -w /work $(IMAGE) /blood/blood
.PHONY: build prepare check test integration container container-test stage bundle validate
build: prepare
	$(BLOOD) build oyster.main -o bin/oyster
	$(BLOOD) build mux.main -o bin/oyster-mux

# Dependencies are pinned in package.lock. This only downloads what is missing.
prepare:
	mkdir -p bin
	$(BLOOD) pkg fetch

check: prepare
	$(BLOOD) check src/
	$(BLOOD) lint src/
	$(BLOOD) check mux/
	$(BLOOD) lint mux/

test: build
	$(BLOOD) test src/
	$(BLOOD) test mux/
	$(MAKE) integration

integration:
	PATH="$(CURDIR)/bin:$$PATH" python3 tests/terminal_test.py "$(CURDIR)/bin/oyster"
	python3 tests/workspaces.py
	python3 tests/recovery.py
	python3 tests/boundaries.py
	python3 tests/native.py
	python3 tests/parity.py
	python3 tests/daily.py

container: prepare
	$(PODMAN) build oyster.main -o bin/oyster
	$(PODMAN) build mux.main -o bin/oyster-mux

container-test: container check
	$(PODMAN) test src/
	$(PODMAN) test mux/
	$(MAKE) integration

# Local staging only. Use a private prefix so runtime files cannot be replaced
# by another user.
stage: prepare
	install -d "$(DESTDIR)$(PREFIX)/bin" "$(DESTDIR)$(PREFIX)/lib/oyster/bin"
	install -m755 bin/oyster "$(DESTDIR)$(PREFIX)/lib/oyster/bin/oyster"
	install -m755 bin/oyster-mux "$(DESTDIR)$(PREFIX)/lib/oyster/bin/oyster-mux"
	install -m644 LICENSE licenses/* "$(DESTDIR)$(PREFIX)/lib/oyster/"
	install -d "$(DESTDIR)$(PREFIX)/lib/oyster/runtime" "$(DESTDIR)$(PREFIX)/lib/oyster/integrations" "$(DESTDIR)$(PREFIX)/lib/oyster/examples/pearls"
	install -m644 runtime/*.lua "$(DESTDIR)$(PREFIX)/lib/oyster/runtime/"
	install -m644 integrations/.zshrc integrations/bashrc integrations/common integrations/fish.fish integrations/node.cjs integrations/python.py integrations/README.md "$(DESTDIR)$(PREFIX)/lib/oyster/integrations/"
	install -m644 examples/init.lua "$(DESTDIR)$(PREFIX)/lib/oyster/examples/"
	install -m644 examples/pearls/*.lua "$(DESTDIR)$(PREFIX)/lib/oyster/examples/pearls/"
	ln -sfn ../lib/oyster/bin/oyster "$(DESTDIR)$(PREFIX)/bin/oyster"

# Optional private, relocatable package. No registry or network operations.
bundle:
	@set -eu; umask 022; stage=$$(mktemp -d); trap 'rm -rf "$$stage"' EXIT; \
	$(MAKE) stage DESTDIR="$$stage" PREFIX=/oyster; \
	tar -C "$$stage" -czf bin/oyster-local.tar.gz oyster

validate: bundle integration
	python3 tests/platform_smoke.py bin/oyster
	python3 tests/resources.py
	PATH="$(CURDIR)/bin:$$PATH" python3 tests/package_test.py
