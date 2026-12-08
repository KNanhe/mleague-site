# M.LEAGUE 中文数据站

中文深色看板包括战队及选手积分榜、半决赛晋级线、当日战报和按比赛日查询的历史归档。默认显示核心排名，展开可查看详细数据。选手榜支持搜索、战队与组织筛选、表头排序和导出当前筛选结果。

## 本地预览

在项目根目录运行 `python3 -m http.server 8000 --directory docs`，打开 [本地看板](http://localhost:8000)。归档以用户提供的 2026-12-08 截图为起点。当前随项目提供的同日快照已通过两站积分核对。网页上的「刷新数据」读取已发布的 JSON。

## 采集与校验

使用 Python 3.12 安装 `requirements.txt`，运行 `python scripts/update.py --dry-run` 检查当天数据。可用 `--date YYYY-MM-DD --jankaku-html /path/file.html --official-json /path/file.json --dry-run` 复核已保存的源文件，指定日期不会使上游返回历史页面。

- 从 [Jankaku 战报](https://jankaku.com/m-league/live) 获取当日完赛积分。仅处理当前常规赛和本项目支持的 2026–27 名单。校验所有场次的结算状态、排名完整性、选手与战队累计分及单场分。非比赛日保留现有数据，比赛尚未完赛时返回状态码 75。
- 使用 [官网统计页](https://m-league.jp/stats/) 公开加载的 JSON 校验个人积分和归属战队。全部匹配后补充场次、顺位分布、平均顺位。源延迟或不一致时仍可发布已通过内部校验的 Jankaku 完赛数据，页面不显示官网已核对，同一天已核对的快照也不会降级。
- 2026-12-08 的 Jankaku 真实页面成功解析 10 队和 40 名选手。前一次抓取的官网数据尚未计入四支队伍的第二场。北京时间 23:00 后再次实测时，支持了 Jankaku 切换后的赛后页面，并核对通过 40 名选手的积分及所属战队。当前归档从初始快照开始，尚未回填此前比赛日。素点、月度变动等字段在自动更新后留空，直到有经验证的数据源。

## GitHub Pages 与 Actions

1. 将项目文件提交到目标仓库的默认分支 `main`，包含隐藏的 `.github` 目录。仓库设置中将 **Pages → Build and deployment → Source** 设为 **GitHub Actions**。
2. 在 **Actions → MLeague data and Pages** 运行一次手动工作流。仅预览当前快照时可取消勾选 `refresh`。部署成功后的网址可在工作流的 `github-pages` 环境中查看。
3. 定时表达式 `0 15 * * 1,2,4,5` 使用 UTC，对应北京时间每周一、二、四、五 23:00。遇未完赛会间隔 10 分钟重试，最多尝试三次。GitHub 可能延迟执行整点任务。
4. 有效快照及历史归档由工作流提交至 `main`，同次运行直接上传 `docs` 并部署，无需个人访问令牌。若仓库限制向 `main` 推送，数据提交步骤须符合该仓库的分支规则。

网站已部署至 [M.LEAGUE 中文数据站](https://knanhe.github.io/mleague-site/)。2026-12-09 的 [GitHub Actions 手动测试](https://github.com/KNanhe/mleague-site/actions/runs/48104838467) 验证了非比赛日保留快照、构建和发布。首个正式比赛日的定时触发仍待验证。
