# 开放 API 接口文档

## 一、接入方式
所有接口采用 HTTPS + JSON，基础地址为 https://api.yunshu.example/v1。
请求头需携带 Authorization: Bearer <token>，token 在管理后台「开放平台」中生成。

## 二、频率限制
默认每个租户每分钟 600 次请求，单个 IP 每分钟 300 次。
超出限制返回 HTTP 429，响应头 X-RateLimit-Reset 给出重置时间。
企业版可申请提升至每分钟 3000 次。

## 三、核心接口
GET /tickets 查询工单列表，支持 page、size、status、created_after 参数；
POST /tickets 创建工单，必填字段 title、type、priority；
GET /tickets/{id} 查询工单详情；
POST /tickets/{id}/comments 追加工单备注。

## 四、分页
列表接口统一使用 page（从 1 开始）和 size（默认 20，最大 100）分页。
返回体包含 total、page、size、items 四个字段。

## 五、错误码
400 参数错误；401 token 无效；403 无权限；404 资源不存在；429 频率超限；500 服务端异常。