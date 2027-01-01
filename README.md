# 一加 15 PLK110 · GKI 兼容性实验（CT0 / CT1）

**不可刷入。** 已知 CT1 与实机模块存在符号版本冲突。这里是针对 PLK110 开发的构建与验证工具，不是完整欧加内核，也不分发厂商驱动。编译成功不表示可以启动。

手动构建默认 `ct0`：同一 GKI 工具链和 KMI 保护配置，不加容器片段或 Binder IPC 补丁，用于排查构建基线。`ct1` 才加入容器功能和对应补丁。两者不共用编译缓存；不是原厂签名构建。用同一套实机模块离线比较两个版本，切勿将手机数据上传到公开 Actions。

仅使用 GitHub 托管的 Ubuntu x64，浅拉源码时并行下载工具链并校验。仅缓存 ccache 编译对象（每个配置键约 1800M 上限），不缓存整个构建目录或签名密钥。首次运行没有热缓存；耗时看 Actions 步骤和摘要，缓存命中不代表链接、Rust 和 BTF 等阶段可以跳过。

适配目标：OnePlus 15 国行 PLK110，Android 16 GKI 6.12.69，KMI 6，arm64 4K，实验性容器支持。**不是现成的刷机 ZIP**，不含手机镜像、签名私钥、厂商模块、KernelSU 或自动刷写功能。先验证兼容性再考虑部署；原有 root 和依赖它的 Chroot 不保证可用。

- 社区源码 [cctv18](https://github.com/cctv18/android_gki_kernel_common/tree/5fd39602326ec050bf53ae07528e1fe1ecefb531)，备用镜像 TheGreatEclipse/android_kernel_spinel。验证 Git commit 和 tree、KMI、Clang。项目使用源码引用，不在仓库提交整棵内核树。
- GitHub Actions → PLK110 容器增强 GKI 6.12.69 → Run workflow。保留 GKI CFI、SELinux、版本校验、模块保护，使用独立后缀。保持原始串口配置，不引入串口增强。不是 Google 签名的 GKI，也不是原厂 Kleaf 构建的逐位复现。
- 产物（成功时）：Image、Image.gz、Image.lz4、编译配置、vmlinux.symvers、工具链、SHA256SUMS。失败时仅有诊断文件，切勿当成镜像。不要导出签名私钥。容器运行仍依赖 Android SELinux、cgroup 层级、网络权限及用户空间，不能保证 Docker、Droidspaces 和浏览器沙箱都可直接运行。
- `config/containers.fragment`：PID、IPC、USER 等命名空间，SysV IPC、POSIX 消息队列、cgroup PIDs 和设备控制、tmpfs ACL/xattr、虚拟网卡与网桥过滤。沿用 legacy iptables 路线，未全局修改防火墙。新增用户命名空间和网络功能扩大内核攻击面，不应开放不可信用户访问。

## 单任务性能控制

仅限这台手机的 Debian Gold。把 `tools/ct-run` 放到 `~/.local/bin/ct-run` 并赋予执行权限。借助 nice 和任务亲和性，不调电压、频率上限和温控，不覆盖 Android 调度与 cpuset。模式只影响当前命令和继承参数的子任务，无法保证固定功率或能耗下降。

```sh
ct-run eco make -j3       # CPU 0–5 与允许集合的交集，nice 至少 8
ct-run balanced make -j4  # 保留可用核心，nice 至少 3
ct-run native make -j4    # 原生策略，不提权
```

## 版本核验（仅本地）

`tools/modabi.py collect` 从标准输入的 tar 流解析 ARM64 .ko 版本表，生成本地 TSV，不解包、不加载任何模块。`python3 tools/modabi.py check work/device.tsv path/to/vmlinux.symvers` 检查同名符号的 CRC。有明确不匹配时返回 2，不可依赖该内核启动。未解析的符号需要继续比对模块间导出；无已知冲突也不证明签名、KMI、布局、AVB、启动或运行正常。

## 查看本机状态

在 Gold 目录下安装可执行的 `tools/ct-stat` 到 `~/.local/bin/ct-stat`。运行 `ct-stat` 查看整机电池温度、CPU/GPU 瞬时频率与 10 秒平均资源等待占比（PSI），或用 `ct-run eco ct-stat` 核对当前模式。无需 root，不常驻、不联网。PSI 反映有任务等待某类资源的时间占比，不是 CPU 使用率。实机的 `power_now` 返回 0，`current_now` 单位不明确，因此不推断瓦数。

## IPC 命名空间与 Rust Binder

`patches/0001-rust-binder-ipc.patch` 针对锁定的 6.12.69 提交。在 `CONFIG_IPC_NS=y` 和 Rust Binder 模块并存时，原版 rust_binderfs 依赖未导出的 `init_ipc_ns` 和 `put_ipc_ns`。补丁在 Binder 内置部分提供初始命名空间判断及引用释放两个接口，并在 `ANDROID_RUST_BINDER_IPC` 符号命名空间中 GPL 导出，模块显式导入。不把全局命名空间对象或原始函数加入公共导出，不修改 Binder 的设备保留策略、引用获取与释放时机。保留 MODPOST，构建后检查两个导出是否存在。符号命名空间是依赖声明，不是模块访问控制。此补丁针对本次源码构建，不替换手机自带的模块。
