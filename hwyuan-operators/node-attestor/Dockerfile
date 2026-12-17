# node-attestor image（任務 0.28）
#
# 交叉編譯：本機（arm64）建 amd64 binary（控制節點為 amd64），
# image 用 scratch＋僅 COPY（無 RUN 層），--platform linux/amd64 不需要模擬器。
#
# 建檔：
#   cd hwyuan-operators
#   GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -o node-attestor/cmd/node-attestor/node-attestor ./node-attestor/cmd/node-attestor
#   docker build --platform linux/amd64 -f node-attestor/Dockerfile -t <ECR>/hwyuan/node-attestor:w2 .
#   docker push <ECR>/hwyuan/node-attestor:w2
FROM --platform=$BUILDPLATFORM alpine:3.20 AS certs
FROM scratch
# AWS API（HTTPS）需要 CA；in-cluster API CA 由 static pod 掛載的 SA token 路徑提供。
COPY --from=certs /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY node-attestor/cmd/node-attestor/node-attestor /node-attestor
USER 65534:65534
ENTRYPOINT ["/node-attestor"]
