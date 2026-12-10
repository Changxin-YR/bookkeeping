# DEPLOY-v1 · 腾讯云生产部署（手动执行）

- 执行时间：2026-12-10 10:43 ~ 11:05 (Asia/Shanghai)
- 执行人：DSH（root agent）
- 目标服务器：`1.14.148.15`（腾讯云 CentOS 7，Docker 26.1.4 / Compose v2.27.1，宿主机 Nginx 1.20.1）
- 访问地址：<https://23331.cloud/bookkeeping/>
- 代码仓库：`git@github.com:Changxin-YR/bookkeeping.git`（main @ `61a6270`）

## 1. 清理范围（按用户确认：直接删除，GitHub 有备份）

| 对象 | 处理 |
| --- | --- |
| `/opt/portfolio`（soloops / helm / frameforge / am 子站及运行时 minio、redis、qdrant） | 目录删除、容器与镜像清理 |
| `/opt/resume`（`/resume/` 简历静态站） | 目录删除 |
| 旧 nginx 站点配置（`23331.cloud.conf`、`portfolio-*.conf`、`.bak-*`） | 删除并替换为新站点配置 |
| 遗留进程（uvicorn 8101/8103、celery、dispatcher） | 停止（存在自动拉起，最终已确认无监听） |
| `mysqld` 系统服务 | 停止、取消开机自启并 `mask`；`/var/lib/mysql` 先归档到 `/root/mysql-data-final-*.tar.gz`（48 MB）后删除（原 307 MB） |
| Docker 镜像 / 构建缓存 | `image prune -af`、`builder prune -af`、`volume prune -f` |

删除前快照保存在服务器 `/root/bookkeeping-migration/20261210-104338/`（旧 nginx 配置、容器/镜像清单、端口清单、certbot 证书清单）。

**保留项**：Let's Encrypt 证书（`/etc/letsencrypt/live/23331.cloud`，有效期至 2027-02-06，`adp-certbot-renew.timer` 仍 active）、Nginx、SSH、Docker 本体、`/opt/python`、`/opt/nodejs`、`/opt/certbot-venv`。

## 2. 部署形态

- 代码上传：`git archive HEAD` 打包（1.6 MB）→ SFTP → `/opt/bookkeeping`，不依赖服务器上的 Git。
- 运行方式：`/opt/bookkeeping/deploy` 下 `docker compose up -d --build`，三个容器均 `restart: unless-stopped`。
  - `bk-postgres`：`postgres:16`（Debian）
  - `bk-backend`：FastAPI + uvicorn，启动时 `alembic upgrade head`
  - `bk-web`：Nginx 静态站点 + `/api/` 反代，宿主端口 `127.0.0.1:18081`
- 密钥：`deploy/.env` 由 `openssl rand` 现生成（`0600`），未进入仓库。
- 宿主 Nginx：`/etc/nginx/conf.d/23331.cloud.conf`
  - `/bookkeeping/` → `http://127.0.0.1:18081/`（剥前缀）
  - `/api/` → `http://127.0.0.1:18081/api/`
  - `/` → 302 `/bookkeeping/`；`www` → 301 主域；HTTP → 301 HTTPS；HSTS 已下发

## 3. 本轮遇到的问题与修复

1. **`postgres:16-alpine` 起不来**：`could not write to file "postmaster.pid": Operation not permitted`。
   根因是 Docker 26 默认 seccomp 在 3.10 内核上拦截 musl 版 PostgreSQL 的系统调用；同参数 `seccomp=unconfined` 可启动，Debian 版 `postgres:16` 默认即可运行。
   **决策**：改用 `postgres:16`（Debian），不关闭数据库容器的 seccomp。已在 `deploy/docker-compose.yml` 注释说明。
2. **Docker 未开机自启**：`systemctl is-enabled docker` 为 `disabled`，已改为 `enabled`，避免重启后容器不再拉起。
3. **www 与主域 443 冲突**：新增 www 301 块后与主 server 的 `server_name` 重叠，已将主 443 块收敛为 `23331.cloud`，冲突警告消除。
4. **`deploy/*.sh` 在服务器上带 CRLF**：`git archive` 导出时受 `core.autocrlf=true` 影响，把 LF 的 blob 转成了 CRLF，执行报
   `/usr/bin/env: bash\r: No such file or directory`。已新增 `.gitattributes`（`*.sh text eol=lf`）并用
   `git -c core.autocrlf=false archive` 重新导出、重新解包，脚本恢复 LF。

## 4. 验证结果

| 项目 | 结果 |
| --- | --- |
| `https://23331.cloud/bookkeeping/` | 200，HTML 引用 `/bookkeeping/assets/*` |
| 深链接 `/bookkeeping/dashboard`、`/bookkeeping/transactions/12/edit` | 200，SPA 正常接管并跳登录 |
| 静态资源 `/bookkeeping/assets/index-*.js` | 200 |
| `/api/v1/health` | 200 `{"status":"ok","timezone":"Asia/Shanghai"}` |
| `POST /api/v1/auth/login`（admin） | 200，返回 token |
| `GET /api/v1/accounts`、`/api/v1/stats/monthly` | 200 |
| 旧 `/resume/` | 404（已下线） |
| www / HTTP 跳转 | 301 → `https://23331.cloud/bookkeeping/` |
| 浏览器实测（Headless Chrome + CDP） | 登录页渲染 → 填表提交 → 跳转 `/bookkeeping/dashboard` → localStorage 有 token → 仪表盘各模块渲染 → 深链接刷新仍保持登录 |
| 数据库 | 14 张表迁移完成；`users=1`、`categories=52`、`keyword_rules=13` |
| 资源 | 磁盘 25 G 可用；内存可用 2.9 G（清理前 1.2 G） |

## 5. 账号

- 已通过 CLI 创建 `admin` 并灌入默认两级分类与关键词规则。
- 初始密码通过对话交付，未写入仓库、日志或本文档；建议首次登录后在「账户管理」内自行修改。

## 6. 备份与待确认

- **每日备份已配置**：root crontab `0 3 * * * /opt/bookkeeping/deploy/backup.sh >> /var/log/bk-backup.log 2>&1`，
  目录 `/var/backups/bookkeeping`（0700），单文件 0600，保留 30 天，每次附带清理过期 idempotency key / preview 批次。
- 已实测两次：一次带 `VERIFY_RESTORE=1` 完成「备份 → 隔离库 `bk_restore_verify` 还原 → 核心表可读 → 自动销毁」全链路，
  一次用 `env -i PATH=/usr/bin:/bin` 模拟 cron 最小环境，均成功（dump 约 9.7 KB）。
- 证书续期为原有 `adp-certbot-renew.timer`，未改动；`/var/lib/adp-acme` webroot 保留在 80 端口 ACME location 中。
- 备份日志已加 `/etc/logrotate.d/bk-backup`（weekly / rotate 8 / compress / 0600），已强制轮转验证一次。
- 旧 MySQL 数据目录已删除，归档 `/root/mysql-data-final-20261210-110904.tar.gz`（48 MB）保留，确认无用后可一并删除。
- Android APK 未重新打包；`VITE_BASE_PATH` 默认 `/`，不影响 Capacitor 构建。

## 7. 安卓安装包

- 产物：`bookkeeping-v1.0-debug.apk`（4.65 MB，`applicationId=com.selfhost.bookkeeping`，
  versionName `1.0`，minSdk 26，targetSdk 37，label「极简记账」，Debug 签名）。
- 构建链（本机现装）：Temurin JDK 21.0.13.1（清华镜像）、Android cmdline-tools + `platforms;android-37.0` +
  `build-tools;37.0.0`、Gradle 9.8.2（腾讯镜像，`services.gradle.org` 在国内被重置）、AGP 9.4.1。
- 内置服务器地址：构建时注入 `VITE_DEFAULT_SERVER_URL=https://23331.cloud`，安装后无需在登录页
  填写「配置服务器地址」即可直连；网页端未设置该变量，仍走同源 `/api/v1`。
- 校验：`aapt2 dump badging` 元信息正确；`apksigner verify` 通过（Android Debug 证书）；
  APK 内 `assets/public/assets/index-*.js` 已确认包含 `23331.cloud`；SHA-256
  `2579AF1F48EA39560622F84995CE976A0BB38D3D23667B1AB0EA6F55AD676C3F`。
- 注意：Debug 包允许明文 HTTP（便于模拟器/局域网联调），正式分发若要收紧需改回 Release 构建并配置签名。

