# 部署香港赛马分析智能体

## 推荐结构

用户浏览器访问你的网页，网页请求你的后端，后端再调用大模型 API。真实 API Key 只放在服务器环境变量里，不放到前端。

## 必填环境变量

```text
HOST=0.0.0.0
APP_ACCESS_CODE=给同学的访问码
OPENAI_BASE_URL=https://aifxo.com/v1
OPENAI_API_KEY=你的真实 API Key
OPENAI_ODDS_MODEL=gpt-5.2
OPENAI_API_MODE=chat
```

`PORT` 通常由部署平台自动提供，不需要手动填。

## Render 部署

1. 把项目上传到 GitHub。
2. 在 Render 新建 Blueprint 或 Web Service。
3. 如果用 Blueprint，选择仓库里的 `render.yaml`。
4. 在 Render 的 Environment 里填 `OPENAI_API_KEY` 和 `OPENAI_BASE_URL`。
5. 设置 `APP_ACCESS_CODE`，把这个访问码发给同学。
6. 部署完成后打开 Render 给你的网址。
7. 访问 `/api/health`，看到 `{"ok": true}` 即代表后端可用。

## Railway 部署

1. 新建 Railway Project 并连接 GitHub 仓库。
2. Build command:
   ```text
   pip install -r requirements.txt && npm install
   ```
3. Start command:
   ```text
   python server.py
   ```
4. 设置环境变量：
   ```text
HOST=0.0.0.0
APP_ACCESS_CODE=给同学的访问码
OPENAI_BASE_URL=https://aifxo.com/v1
OPENAI_API_KEY=你的真实 API Key
   OPENAI_ODDS_MODEL=gpt-5.2
   OPENAI_API_MODE=chat
   ```

## 注意

- 不要把真实 API Key 写入代码或发给同学。
- 已支持 `APP_ACCESS_CODE`。公开部署时务必设置，否则别人拿到网址也能消耗你的 API。
- 赔率网页抓取依赖外部站点稳定性，失败时系统会显示失败原因或使用缓存。
- 免费云平台可能会休眠，第一次打开会慢一些。
