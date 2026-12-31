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
