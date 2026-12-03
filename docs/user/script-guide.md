# 自动化脚本编写与结果规范

## 一轮一个进程

脚本启动后读取本轮参数、完成一轮业务、写入结构化结果并退出。不要在入口内自建永久定时循环。任务工作目录是解压包目录，不依赖开发电脑当前目录。真实文件、浏览器和接口操作都在任务绑定的执行电脑发生。

ZIP根目录包含 main.py、script_sdk.py 和 autojobs.json；SDK从文档中心下载或从完整Skill取得，不另造协议。任务声明例子：

```json
{
  "protocol_version":"0.1",
  "entrypoint":"main.py",
  "requirements":[],
  "required_files":[],
  "browser_executable":null
}
```

entrypoint是包内相对.py路径。声明实际验证的依赖版本，不在业务入口pip安装。browser_executable可按需填执行电脑浏览器绝对路径。设备、Python解释器、参数、超时和定时在中台配置，不写入声明文件。包最大20 MiB，解压后100 MiB、最多1000文件。

## 参数与结果示例

下例读取message和output_file，排他写文件，避免覆盖已有输出：

```python
from pathlib import Path
from script_sdk import get_parameters, write_result

def main():
    try:
        parameters = get_parameters()
        message = parameters["message"]
        output = Path(parameters["output_file"])
        if not isinstance(message, str) or not message:
            raise ValueError("message不能为空")
        with output.open("x", encoding="utf-8") as stream:
            stream.write(message + "\n")
        write_result("success", "文件已生成", {"output_file": str(output)})
        return 0
    except (OSError, KeyError, TypeError, ValueError) as error:
        write_result("failed", "参数或文件操作失败，请检查输入和目录", error={"code": "FILE_JOB_FAILED", "exception_type": type(error).__name__})
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
```

示例不是通用业务实现。正式脚本验证参数类型、目录/文件名边界、覆盖/重跑策略，避免自由文件名逃逸目录。敏感凭据不放在参数、ZIP、日志或结果中。路径参数在执行电脑环境检查，脚本还需做业务检查。

执行端注入AUTOJOBS_RUN_ID、AUTOJOBS_PARAMETERS_PATH、AUTOJOBS_RESULT_PATH和AUTOJOBS_CANCEL_PATH；脚本不硬编码这些路径。get_parameters返回值字典；平台任务参数是带kind的列表，两者不能混淆。

只有业务文件写完/接口回执确认后写success并退出0。失败写failed及脱敏错误说明并非零退出。不能只print、只退出0或吞异常后仍报成功。SDK结果整体最多1 MiB、message最长4096字符，只放JSON值，禁止NaN/Infinity；文件返回路径、数量和摘要，不把截图二进制或完整表格塞入结果。

## 停止、网页、外部写入

耗时循环定期调用cancellation_requested；收到停止后不再新增业务，清理自己创建的资源。自启浏览器自己关闭；连接已有浏览器时不关闭用户整个会话。Python依赖安装不等于浏览器二进制、驱动和登录已就绪；扫码/验证码交接维护人员。

接口和网页调用设置有限超时，只对可安全重复的操作有限重试。中台请求幂等只防重复创建运行，业务写入仍需业务编号/回执核验。部分失败是否算失败需按业务约定，不擅自把零记录/部分失败当成功。

## 测试和交付

完整Skill包含初始化模板、SDK、3项真实子进程接入测试和显式打包工具。直接python main.py一般缺少执行端环境；用临时参数/结果路径测试，覆盖实际业务、空输入、非法参数、重复和失败，最终在目标电脑试跑。不要递归上传虚拟环境、测试数据、业务Excel或秘密文件。

钉钉由中台根据脚本结果发送，业务脚本不保存机器人Webhook。脚本结果在运行API中是外层result的ScriptOutcome，实际业务值位于result.result；HTTP查询成功不能代替业务成功核验。
