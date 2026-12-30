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
