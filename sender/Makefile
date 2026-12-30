.PHONY: test build
test:
	go test -count=1 ./...
	go vet ./...
build:
	mkdir -p ../dist
	CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o ../dist/nova-send-amd64 .
	CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags="-s -w" -o ../dist/nova-send-arm64 .
	cd ../dist && (sha256sum nova-send-amd64 nova-send-arm64 && if test -f arm64/owly; then sha256sum arm64/owly arm64/owlyd; fi) > SHA256SUMS

.PHONY: bundle
bundle: test build
	bash integration/package.sh

.PHONY: check-build
check-build:
	mkdir -p ../dist
	CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o ../dist/nova-check-amd64 ./cmd/nova-check
	CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags="-s -w" -o ../dist/nova-check-arm64 ./cmd/nova-check
	cd ../dist && sha256sum nova-check-amd64 nova-check-arm64 > nova-check.sha256

.PHONY: ble-build
ble-build:
	mkdir -p ../dist
	for arch in amd64 arm64; do CGO_ENABLED=0 GOOS=linux GOARCH=$$arch go build -trimpath -ldflags="-s -w" -o ../dist/nova-ble-wake-$$arch ./cmd/nova-ble-wake || exit 1; done
	cd ../dist && sha256sum nova-ble-wake-amd64 nova-ble-wake-arm64 > nova-ble.sha256

.PHONY: lite-build
lite-build:
	mkdir -p ../dist
	for arch in amd64 arm64; do CGO_ENABLED=0 GOOS=linux GOARCH=$$arch go build -trimpath -ldflags="-s -w" -o ../dist/nova-lite-$$arch ./cmd/nova-lite || exit 1; done
	cd ../dist && sha256sum nova-lite-amd64 nova-lite-arm64 > nova-lite.sha256

.PHONY: lite-bundle
lite-bundle: lite-build
	@set -eu; mkdir -p ../.tmp; work=$$(mktemp -d ../.tmp/lite-package.XXXXXX); \
	trap 'rm -rf "$$work"' EXIT; \
	cp cmd/nova-lite/README.md ../dist/nova-lite-amd64 ../dist/nova-lite-arm64 "$$work/"; \
	chmod 755 "$$work"/nova-lite-*; chmod 644 "$$work"/README.md; \
	(cd "$$work" && sha256sum README.md nova-lite-* > SHA256SUMS); \
	tar -czf ../dist/nova-lite-dual-linux.tar.gz -C "$$work" README.md SHA256SUMS nova-lite-amd64 nova-lite-arm64; \
	cd ../dist; sha256sum nova-lite-dual-linux.tar.gz > nova-lite-dual.sha256
