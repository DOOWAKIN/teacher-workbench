# API 与数据说明

## 通用约定

- 前缀：`/api/v1`。
- 教师接口：依赖登录接口签发的 `TW_SESSION` Cookie。
- 学生接口：服务端根据 TCP 连接的真实来源 IP 定位座位，并结合当前激活课次班级确定身份；客户端不能通过 JSON 提交任意 IP 来冒充其他座位。
- 直接返回业务 JSON（对象或数组），文件接口直接返回二进制附件；错误返回 `{"ok":false,"error":"错误码","message":"可读原因"}`。

## 主要接口清单

| 模块 | 方法 | 地址 | 权限 |
|---|---|---|---|
| 认证 | POST | /api/v1/auth/login | 公开，返回会话Cookie |
| 认证 | POST | /api/v1/auth/logout | 公开 |
| 班级 | GET/POST | /api/v1/teacher/classes | 教师 |
| 学生 | GET/POST | /api/v1/teacher/classes/:id/students | 教师 |
| 学生导入 | POST multipart | /api/v1/teacher/classes/:id/import | 教师 |
| 教室 | GET/POST/PUT | /api/v1/teacher/rooms[/:id] | 教师 |
| 排座视图 | GET | /api/v1/teacher/seating?class_id=&room_id= | 教师 |
| 自动排座 | POST | /api/v1/teacher/seating/auto | 教师 |
| 拖动/解除座位 | POST | /api/v1/teacher/seating/assign 或 /unassign | 教师 |
| IP 预览/保存 | POST | /api/v1/teacher/ip-plans/preview 或 /ip-plans | 教师 |
| 试用/正式/停止核对 | POST | /api/v1/teacher/ip-plans/:id/trial、/:id/activate、/stop-trial | 教师 |
| 座位识别 | GET | /api/v1/student/context 或 /student/seat-check | 自动IP |
| 课次 | GET/POST | /api/v1/teacher/lessons | 教师 |
| 课次详情/状态 | GET / POST | /api/v1/teacher/lessons/:id[/status] | 教师 |
| 手动签到 | POST | /api/v1/teacher/lessons/:id/attendance | 教师 |
| 学生签到 | POST | /api/v1/student/attendance/checkin | 口令+IP |
| 作业 | GET/POST | /api/v1/teacher/homework | 教师 |
| 作业详情 | GET | /api/v1/teacher/homework/:id | 教师 |
| 学生额度 | POST | /api/v1/teacher/homework/:id/quota | 教师 |
| 批改 | POST | /api/v1/teacher/submissions/:id/review | 教师 |
| 学生作业 | GET/POST | /api/v1/student/homework[/:id/submit] | 班级+学生上下文 |
| 文件下载 | GET | /api/v1/files/homework/:id?kind=attachment或submission | 教师或文件所有者 |
| 题库 | GET/POST/DELETE | /api/v1/teacher/questions[/:id] | 教师 |
| 题库导入 | POST | /api/v1/teacher/questions/import | 教师 |
| 考试 | GET/POST | /api/v1/teacher/exams | 教师 |
| 成绩详情 | GET | /api/v1/teacher/exams/:id | 教师 |
| 发布成绩项 | POST | /api/v1/teacher/exams/:id/publish | 教师 |
| 人工复核 | POST | /api/v1/teacher/answers/:id/review | 教师 |
| 学生考试 | GET | /api/v1/student/exams[/:id/paper或/result] | 参考班级+学生上下文 |
| 保存/交卷 | POST | /api/v1/student/exams/:id/save 或 /submit | 学生上下文 |
| 备份 | GET/POST | /api/v1/teacher/backups | 教师 |
| 复制U盘 | POST | /api/v1/teacher/backups/copy-usb | 教师 |

## 关键数据表关系

- `classes` 1—N `students`。
- `rooms` 1—N `seats`；`ip_plans` 属于 `rooms`，`ip_bindings` 连接 `plan_id + ip` 与 `seat_id`。
- `seat_assignments` 保存“某班级学生当前坐在哪个座位”，带班级+座位、班级+学生双唯一约束。
- `lessons` 是一次实际课堂；`lesson_seats` 是开课时的座位快照；`attendance` 保存签到状态并约束同课次学生唯一。
- `homeworks` 属于一个发布班级；`submissions` 是学生的一次提交版本；`submission_files` 保存具体文件。`student_quotas` 保存个别学生的额外额度和间隔重置时间。
- `questions` 是可复用题库；创建 `exams` 时复制到 `exam_questions`，所以原题库修改不影响既有考试。
- `attempts` 保存某学生一场考试唯一的答卷、开始时间、个人截止时间及持久化的随机题序/选项顺序；`answers` 保存每题作答和人工复核状态。
