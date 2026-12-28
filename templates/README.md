# 导入模板

系统不依赖静态 Excel 文件也能工作，教师端下载模板时由后端使用 Python 标准库即时生成：

- 学生名单模板：`GET /api/v1/teacher/templates/students.xlsx`
- 题库模板：`GET /api/v1/teacher/templates/questions.xlsx`

本地交付压缩包另外附带两份现成的 `.xlsx` 文件，便于离线直接使用；源码仓库不重复保存这些二进制文件。
