# XMR Docker Web 挖矿管理系统

一个用于**自有或明确获准使用的 Linux 主机**的 XMRig Web 管理面板。首次访问初始化管理员；登录后配置矿池、XMR 钱包和 CPU 使用提示，再从网页启动/停止挖矿。


## 功能

- 首次访问创建管理员；创建后初始化入口关闭。
- 管理员登录、服务端密码哈希、会话保护和 CSRF 校验。
- 后台配置 Stratum 矿池、Monero 主钱包地址。
- CPU 线程使用提示（XMRig `--cpu-max-threads-hint`）。
- 启动/停止 XMRig、查看日志、轮询算力/运行状态。
- Docker Compose 持久化配置，容器资源上限与非 root 运行。

## 环境要求

- 已安装 Docker Engine 和 Docker Compose 插件。
- 建议 Linux x86_64 主机；XMRig 在构建阶段从官方 GitHub 源码编译。
- 具备可访问的 XMR 矿池网络连接。
- 挖矿会持续占用 CPU、电力并产生费用；请先确认服务商政策。

## 部署

1. 解压 ZIP，进入项目目录。
2. 复制环境变量模板：

   ```bash
   cp .env.example .env
   ```

3. 生成强随机密钥并写入 `.env` 的 `APP_SECRET`：

   ```bash
   openssl rand -hex 32
   ```

4. 构建并启动：

   ```bash
   docker compose up -d --build
   ```

5. 浏览器访问 `http://服务器IP:8080`。首次访问创建管理员账号和至少 12 位密码。
6. 登录后台，填写矿池地址，例如 `stratum+tcp://pool.example.com:3333`，填写自己的 XMR 主钱包地址，调整 CPU 使用提示并保存。
7. 点击“开始挖矿”。算力与状态每 5 秒刷新；日志可在“查看日志”中查看。

## 常用命令

```bash
docker compose logs -f
docker compose restart
docker compose down
```

`docker compose down -v` 会删除持久化卷中的管理员和配置数据，谨慎使用。

## CPU 限制说明

后台的 CPU 滑块设置 XMRig 的 `--cpu-max-threads-hint`，它是线程使用提示，不是严格的 CPU 百分比。`docker-compose.yml` 中 `cpus: "4.0"` 是容器级 CPU 硬上限，可按主机能力调整。不要把硬上限设为超过你愿意分配的资源。

## 安全建议（重要）

- 不要把管理面板直接暴露到公网。优先使用 VPN、SSH 隧道或反向代理加 HTTPS，并配置防火墙只允许可信 IP。
- 若通过 HTTPS 反向代理访问，可在 Compose 环境变量中设置 `COOKIE_SECURE=1`（当前模板默认 HTTP 本地访问）。
- 修改 `.env` 中的 `APP_SECRET` 前请先停止容器；更换密钥会使现有会话失效。
- 不要将 `.env`、钱包地址或日志提交到公开仓库。
- 钱包地址属于收款地址，不要在网页中输入助记词或私钥。
- 此项目没有隐藏运行、远程植入或绕过宿主机授权的功能。

## CPU 架构与兼容性

当前 Dockerfile 会在构建时从 XMRig 官方仓库拉取最新源码并编译，因此首次构建需要网络和编译资源。推荐先在 amd64 Linux 上部署。ARM64 能否成功取决于 XMRig 及其依赖在目标平台的构建支持。

## 故障排查

- 查看构建日志：`docker compose build --no-cache`
- 查看运行日志：`docker compose logs -f`
- 矿池连接失败：检查域名、端口、防火墙和矿池是否允许连接。
- 算力显示 0：确认 XMRig 已启动、矿池连接成功，并检查日志中的错误。
- 登录会话问题：确认访问地址一致；若启用了 HTTPS，设置 `COOKIE_SECURE=1`。
