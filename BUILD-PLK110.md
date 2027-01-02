# 一加 15 PLK110：CT11OKI / CT11GKI 源码与构建

面向 SM8850、Android 16 GKI 6.12.69、KMI 6、ARM64 4 KiB。源码树为修改后的 **common**，不含闭源厂商驱动、固件、SukiSU、签名密钥、设备分区或刷写工具。未验证 ColorOS 启动，不能直接刷入。

## CT11OKI：在 CT11GKI 上增加 0015

`ct11oki` 独立后缀，继承下述 GKI 模块信任适配，产物名 `ct11oki-module-policy`。`ct11gki` 不含 0015，继续作为对照。两个配置的实际镜像必须按提交号和摘要区分。

## CT11GKI：原厂 GKI 模块信任适配

在 CT11FRAME 的十份补丁之后应用 0014，使用独立版本后缀及 `CONFIG_SYSTEM_TRUSTED_KEYS="gki-16372235.pem"`。只适用于对应的 Google GKI 构建，不能泛化到另一版固件。

- 运行器用 `tools/gki_cert.py` 校验 Google 发布的 16372235 ARM64 4K Image.gz 摘要、版本及公开 X.509 证书指纹，生成 `work/common/out/gki-16372235.pem`。不更换构建签名私钥，不接受任意证书或向手机安装证书。内核通过内建可信密钥环同时信任该构建签名者，信任范围是该证书签名的模块，非单个文件。
- `ct11gki-module-policy` 保存实际 modpost 的受保护导出与许可导入表、内核及配置摘要、内嵌的额外公开证书。QEMU 单独启用 `module.sig_enforce=1`，验证强制签名生效后用原始 Google system_dlkm 中的 `libarc4.ko` 做加载测试，不在手机执行。原厂 vendor 模块、早期启动顺序和游戏服务不在该测试范围。

在手机本地以 OpenSSL 3 和 Python 读取已核验的公开小清单，分别传入同一成功任务的策略目录、Binder 报告、本地版本表目录和独立记录的 Image SHA256：

```sh
python3 -B -m tools.frame_modules policy binder work IMAGE_SHA256
```

仅对挂载分区匹配 Live build-id 的文件做策略判断；原始文件签名用固定 GKI 证书验证，活动状态不证明文件签名。区分内核和有签名的活动模块所提供的符号、未签名模块互相提供的符号。返回 2 表示检测到策略风险，3 表示仍有活动文件未覆盖，异常表示输入或验证失败。不能用来确认启动或替代 CRC 检查。本地清单及结果不得上传。

## 从 GitHub 免费标准运行器复现

1. 在 `zyd291-Lab/plk110-container-gki` 的 Actions 中选 `build.yml`，分支 `ct11-regression`，`profile=ct11oki`。也可在该仓库已有权限的终端调用：

```sh
gh workflow run build.yml -R zyd291-Lab/plk110-container-gki --ref ct11-regression -f profile=ct11oki
```

2. 只使用公开仓标准 `ubuntu-24.04`，不要从手机编译。工作流依次运行单元测试、`scripts/prepare.sh`、`scripts/build.sh config`、`scripts/build.sh image`、`scripts/build.sh binder`、布局检查和 ARM64 QEMU。固定 common `5fd39602326ec050bf53ae07528e1fe1ecefb531`，Clang r536225、Rust 1.82.0.p2 和 Kleaf crate 标识。`scripts/profile.sh` 依次应用 0001、0003、0005–0009、0011–0015。`config/gki.fragment` 在前，`config/ct11oki.fragment` 在后。无需事先打补丁。
3. 等 `build (ct11oki)` 整体成功。`PLK110-CT11OKI-full-source` 内的 `PLK110-CT11OKI.tar.gz` 已含完整已打补丁的 `common/`、仓库构建配方 `recipe/` 和 `manifest/`。`PLK110-CT11OKI-source` 是单独的小型差异包。`plk110-ct11oki-...` 内的 Image 为实验产物；不能用失败任务上传的诊断产物。请在工作站下载大文件。运行器产物保留 14 天，过期可按同一提交重建。

## 核验完整包（工作站）

在解开 Actions 外层 ZIP 后、空目录中运行：

```sh
set -eu
sha256sum -c SHA256SUMS
tar -xzf PLK110-CT11OKI.tar.gz
cat manifest/source.txt
git init -q common
git -C common -c core.autocrlf=false add -f -- .
test "$(git -C common write-tree)" = "$(sed -n 's/^patched=//p' manifest/source.txt)"
(cd recipe && sha256sum -c ../manifest/inputs.txt)
```

`manifest/` 包含本轮合并配置、工具链、原树/结果树和配方提交号。`common/` 用于直接开发和源码检查，不要重复叠加补丁。复现云端编译时用 `recipe/` 对应提交中的工作流重新获取基线。Git 树一致不承诺不同时间、签名材料和构建环境的 Image 逐位一致。

## OKI 范围与限制

- 从一加公开 SM8850 `frame_info.c` 移植默认余量的帧虚拟负载曲线。仅在非根 cgroup v1 或 v2 的 `cpu.uclamp.min` 收到 `frame FPS ELAPSED_US BUFFERS [RUNTIME_US]` 或显式 `frame-qcom` 样本时计算；没有采样时不主动改策略。详见 README 最后一节。调用方须恢复原值，不在手机上运行来宾测试或修改系统分组。
- 保留 SCX、BPF、频率调节和原厂钩子；检查 HMBird II 所依赖的配置与导出，未重写 WALT、完整游戏服务、厂商 BPF 或调频器。QEMU 验证的是调度约束与容器功能，不是帧率、功耗或热稳定性。
- 不关闭 SELinux、CFI、模块签名和版本检查。原厂模块信任链、早期加载顺序、AVB、SukiSU 和 Chroot 共存、真实设备启动仍需独立确认。不要向公开工作流上传手机数据。
