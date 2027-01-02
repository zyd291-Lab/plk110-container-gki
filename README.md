# 一加 15 PLK110 · GKI 兼容性实验（CT0–CT11）

**不可刷入。** 已知 CT1 与实机模块存在符号版本冲突。这里是针对 PLK110 开发的构建与验证工具，不是完整欧加内核，也不分发厂商驱动。编译成功不表示可以启动。

当前服务网络实验以 **CT11SVC** 为基线。它合并 PIDS 分离存储、网桥过滤、PHYSDEV、ipset、xt_set 和 xt_recent。CT11BPX 用于隔离服务网络配置差异。IPVS、网桥 VLAN 过滤、SYSVIPC 和 v1 devices 保持关闭。详见[服务网络对照](#服务网络对照)和[第 16 轮复核](#第-16-轮复核)。

手动构建默认 `ct0`：同一 GKI 工具链和 KMI 保护配置，不加容器片段或 Binder IPC 补丁，用于排查构建基线。`ct1` 加入全部容器选项和对应补丁。两者各自保存编译缓存；不是原厂签名构建。用同一套实机模块离线比较两个版本，切勿将手机数据上传到公开 Actions。

仅使用 GitHub 托管的 Ubuntu x64，浅拉源码时并行下载工具链并校验。仅缓存 ccache 编译对象（每个配置键约 1800M 上限），不缓存整个构建目录或签名密钥。首次运行没有热缓存；耗时看 Actions 步骤和摘要，缓存命中不代表链接、Rust 和 BTF 等阶段可以跳过。

适配目标：OnePlus 15 国行 PLK110，Android 16 GKI 6.12.69，KMI 6，arm64 4K，实验性容器支持。**不是现成的刷机 ZIP**，不含手机镜像、签名私钥、厂商模块、KernelSU 或自动刷写功能。先验证兼容性再考虑部署；原有 root 和依赖它的 Chroot 不保证可用。

- 社区源码 [cctv18](https://github.com/cctv18/android_gki_kernel_common/tree/5fd39602326ec050bf53ae07528e1fe1ecefb531)，备用镜像 TheGreatEclipse/android_kernel_spinel。验证 Git commit 和 tree、KMI、Clang。项目使用源码引用，不在仓库提交整棵内核树。
- GitHub Actions → PLK110 容器增强 GKI 6.12.69 → Run workflow。保留 GKI CFI、SELinux、版本校验、模块保护，使用独立后缀。保持原始串口配置，不引入串口增强。不是 Google 签名的 GKI，也不是原厂 Kleaf 构建的逐位复现。
- 产物（成功时）：Image、Image.gz、Image.lz4、编译配置、vmlinux.symvers、工具链、SHA256SUMS。检查失败时也可能保留含 Image 的诊断产物。严禁将失败任务的镜像当成候选。不要导出签名私钥。容器运行仍依赖 Android SELinux、cgroup 层级、网络权限及用户空间，不能保证 Docker、Droidspaces 和浏览器沙箱都可直接运行。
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

## 为什么不是直接拿「一加专版」刷机

目标为 **PLK110 / SM8850 / 6.12.69 / android16 KMI 6 / 4K**。区分 GKI、设备驱动和打包工作流：

- 锁定社区 GKI `5fd39602326e`，并核对该版本的 [OPlus 符号清单](https://github.com/cctv18/android_gki_kernel_common/blob/5fd39602326ec050bf53ae07528e1fe1ecefb531/gki/aarch64/symbols/oplus)。编译结束时 `tools/oplus.py` 检查 672 个名字是否由 vmlinux 导出以及 module_layout 是否存在。名字齐全不等于类型布局、CRC 或签名兼容。
- 社区 [一加 15 专用 common 树](https://github.com/cctv18/android_kernel_common_oneplus_sm8850/tree/1fdec1073c8fa24282dcbe8395593759c2ce0d17) 为 6.12.23 / KMI 5，不适合作为本机基线。对应 [欧加 CPU 调度模块树](https://github.com/cctv18/android_kernel_modules_and_devicetree_oneplus_sm8850/tree/067e43edbfe09d98df23286ca2a6c6df1b8caa77/vendor/oplus/kernel/cpu/sched) 提供 sched_assist、frame_boost 等实现的参考，不能证明与当前固件的二进制一致。本项目不从其他版本拼接驱动。
- [欧加 SM8850 社区工作流](https://github.com/cctv18/oppo_oplus_realme_sm8850/blob/bde7443b6c00b20c8867b57809f612b197d54646/.github/workflows/fastbuild_6.12.69_gki.yml) 不是一棵内核源码树。该版本有针对 SYSVIPC、Midas 和调度行为的额外改动，但默认版本标识不同。先对照未改容器的构建，不以修改版本字符串、忽略补丁失败或绕过模块校验来解决问题。

实机数据仅保留在本地。除全量 `modabi.py check` 外，可用 `python3 tools/oplus.py work/common/gki/aarch64/symbols/oplus dist/vmlinux.symvers --device work/device.tsv` 单独查看欧加模块。退出 2 为明确冲突，3 为仍有未解析项或关键样本缺失。通过也不能证明可启动。`vendor_dlkm`、`system_dlkm` 的采样不保证包含所有早期加载的模块。

## 分组定位 ABI 变化

选择 `split` 并行构建六组，每组都从 CT0 基线出发，**不累加**。`ct2` 测网络与存储，`ct3` 测 PIDs 与设备控制器，`ct4p`、`ct4u` 分别测 PID 和 USER 命名空间。`ct5m` 测 POSIX 消息队列与 IPC_NS，`ct5s` 测 SYSVIPC 与 IPC_NS。后两组共享 CT1 的 Binder IPC 补丁。比较两组不能单独归因到 IPC_NS 或补丁。各组独立核对配置和导出，缺失项或混入其他组配置会中止。支持单独重跑。缓存键分组写入，首次可回退到 CT0 的 ccache 对象，由编译器标识、编译参数和输入内容决定是否复用，不复用内核构建目录。结果仅供离线诊断。

## 离线分析模块间依赖

`python3 tools/providers.py collect < modules.tar > work/providers.tsv` 从 ARM64 ELF 导出表读取 `__crc_*` 对应的实际 32 位版本值。合并同一固件各分区的导出与导入表后运行 `python3 tools/providers.py check work/full.tsv work/providers.tsv dist/vmlinux.symvers`。先检查内核同名符号，缺失时再查模块提供方。有多个不同 CRC 时标记歧义。只计静态候选，不保证模块存在于实际启动的挂载视图、已按顺序加载、签名匹配或运行安全。返回 2 表示有冲突；3 表示未发现冲突但有未解析或歧义，不能当成通过。相同文件名可能分布在不同分区。设备数据只在本地 work/ 内分析，禁止上传到 CI。Rust 符号必须全名匹配，不得去掉 crate 标识后判为通过。

## 第二轮：组合与拆分

选择 `refine`，或指定单个配置。所有构建保留模块检查和既有安全机制。这里的 CT6 不是完整 Docker 配置，不含 SysV IPC 和新增 cgroup 控制器。

| 配置 | 相对 CT0 的变化 |
|---|---|
| ct6 | PID_NS、USER_NS、POSIX_MQUEUE、IPC_NS 与 Binder 辅助补丁 |
| ct6f | CT6 加 devtmpfs、tmpfs ACL/xattr、IPv6 NAT 及部分 xtables；不增加桥过滤、MACVLAN、IPVLAN、VXLAN |
| ct2b | 仅桥过滤和 PHYSDEV 组（含自动选择的依赖） |
| ct2v | 仅 MACVLAN、IPVLAN、VXLAN 组（含自动选择的依赖） |
| ct3p、ct3d | 分别只增加 PIDs 或设备控制器 |

对照 ct6f 与 ct6 时注意剩余网络及文件系统选项仍可能相互影响。所有结论以最终 kernel.config 为准。仅使用本地 `python3 tools/layout.py work/stock.btf dist/Image` 比较运行内核的原始 BTF 与 ARM64 Image 内嵌 BTF。比较双方可唯一识别的同名 struct 的大小、直接字段名、位偏移和位宽，不比较类型 ID、字段类型和未具名嵌套类型。关注列表变化返回 2，缺失返回 3；其他差异列出供人工检查。不能替代 CRC、签名、设备启动和运行测试。原厂 BTF、模块清单及各类本地报告不得提交。

### 第三轮：虚拟网卡和 CT6F 增量分解

手动选择 `isolate`，单独使用 `plk110-kmi6-isolate` 并发组，可与 `refine` 同时运行。其余批次与单项复测沿用原并发组。每批最多六个并发任务，实际启动取决于可用运行器。两批均不主动取消运行中的任务。

| 配置 | 对照 | 单独加入的功能 |
|---|---|---|
| ct2m | CT0 | MACVLAN |
| ct2i | CT0 | IPVLAN，另查自动选中的 NET_L3_MASTER_DEV 和 IPVLAN_L3S |
| ct2x | CT0 | VXLAN |
| ct6fs | CT6 | devtmpfs、tmpfs xattr 和 POSIX ACL |
| ct6nat | CT6 | IPv6 NAT 与 MASQUERADE |
| ct6xt | CT6 | xtables ADDRTYPE、CGROUP 匹配及 CHECKSUM 目标 |

前三组与 CT2V、后三组与 CT6F 对读。以 `kernel.config` 和 `changes.txt` 核实自动依赖；单项没有冲突不代表组合也没有冲突。xtables 的 CGROUP 匹配不等同于新增 cgroup 控制器。

### CT7：组合及网络对照（两批可并行）

`combine` 以 CT6F 为对照，`probe` 则从 CT0 单独验证网络依赖。CT7 各组只恢复 CT6F 或 CT0 的编译缓存，不回写七份副本。

| 配置 | 相对对照组的改动 |
|---|---|
| ct7 | CT6F + MACVLAN + VXLAN |
| ct7s | CT7 + 对齐的 SysV IPC 实验 |
| ct7i | CT7 + IPVLAN L2/L3，不含 L3S |
| ct7si | CT7 + 上述两项，验证交互影响 |
| ct7ip | CT0 + IPVLAN L2/L3，关闭 L3S 和 NET_L3_MASTER_DEV |
| ct7l | CT0 + NET_L3_MASTER_DEV，不含 IPVLAN |
| ct7b | CT0 + BRIDGE_NETFILTER 及自动依赖，关闭 PHYSDEV |

`0002` 仅用于 ct7s/ct7si。采用该版本的 `ANDROID_KABI_IGNORE` 宏标记空隙内的新增成员，使它们不参与稳定符号版本计算；因此并不能只看 CRC。没有 packed、改写 CRC、放宽模块加载检查或替换 PID 查找逻辑。在内核编译阶段对字段大小、偏移和 task_struct 大小做硬断言；编译后 `tools/task_gap.py` 要求 BTF 仅在原有空隙新增两个匿名成员，并核对公开 CT6F 产物的全部原直接字段签名。常规布局报告仍将 task_struct 记作变化，不豁免。不能证明完整嵌套类型、OEM 模块访问行为或启动安全。切换基线必须重审。

`0003` 让原本默认开启的 IPVLAN_L3S 可配置；只在指定实验中关闭，不宣称支持 L3S。保留 Netfilter 和已有防火墙功能。对照 CT2I 与 ct7ip/ct7l、CT2B 与 ct7b，关注自动依赖和真正变化的字段。

不增加 CGROUP_PIDS / CGROUP_DEVICE，不复用或移除已有子系统槽位。分别检查 cgroup 数组和子系统编号；原有 CGROUP_BPF 不代表 v1 devices 或 pids 已经可用。

### 区分冲突数量、冲突集合和具体 CRC

在仓库根目录离线运行，参数顺序为本机导入、提供方、目标产物目录、一个或多个对照产物目录。例如：

```sh
python3 tools/abi_delta.py work/full.tsv work/providers.tsv \
  dist/combined/data dist/bridge/data dist/virtual/data
python3 -m unittest discover -s tests
```

先检查各组 `Image`、`kernel.config`、`source.txt`、`vmlinux.symvers` 与本地 SHA256SUMS，要求源提交和 tree 相同；清单本身不是签名。全量导出按名字比较 CRC、导出类别和命名空间。手机样本的冲突键是 `(符号名, 模块要求的 CRC)`，不是模块文件数。`shared_different_crc` 表示同一冲突键但两个内核提供的 CRC 不同。`target_crc_not_reproduced` 表示所有对照都未给出与目标一致的冲突 CRC；即使冲突集合恰等于并集，该值也可能非零。不推断单一根因。未解析和模块候选另列。本工具成功退出仅表示比较完成，不是兼容性放行。只在本地使用手机样本，不上传到 CI。

`modabi.py collect` 只将有有效版本记录的文件写入 TSV。空版本表不是 CRC 匹配：部分文件无记录时返回 3 并在标准错误报告数量；所有文件都不能核验、或发现损坏的版本表时返回 1。即使有部分输出也不能把未覆盖文件计作通过。额外模块的结果须与固定对照样本分开保存。

### CT7 后续：同源 Binder 对照

`bindercheck` 手动并行复测 `ct0`、`ct7i`、`ct7si`。先构建 Image，再用该目录编译模块，并比较 `.config`、Image 及完整 `vmlinux.symvers`，有变化即停止。`tools/binder_versions.py` 检查同一构建中实际生成的 `rust_binder.ko` 的版本表，逐个核对原始符号名及 CRC。额外的小型 `binder-...` 产物只含 CI 生成的版本清单和元数据，不含 `.ko`、签名密钥或设备样本。不得用该结果替代手机原厂 Binder 模块的检查。没有改写模块、符号或系统启动列表。

CT7S / CT7SI 的 BTF 检查另沿类型引用核对两处匿名联合、真实字段、内层指针及链表，不依赖 BTF 编号。原有 `task_struct` 仍如实报告为变化；这不是所有嵌套类型的完整 ABI 比较。

### Rust 工具链单因素复测

`rustp2` 使用 `bindercheck` 的三个原配置、同一社区源码和补丁。只替换 Rust 编译器及配套宿主库、Rust 库源码；保留原来的 Clang、bindgen 与正常模块检查。按社区源码 `build.config.constants` 的 `1.82.0.p2`，在 `scripts/rust-p2.sh` 固定 AOSP 编译工具的提交和子树，核对实际 rustc、sysroot 与合并后的配置，失败不回退。工具链来源单独记在 `toolchain.txt`。内核源码不切换到 OEM 仓库。实验组只读恢复 C 编译缓存。

在本地先比较同配置两轮的源码、配置差异和实际导入，再和原厂模块做精确名称、CRC 对照。构建号相同、同源检查通过或未解析项减少，都不代表与原厂模块兼容；特别要复核原来无法匹配的名称是否转成明确 CRC 冲突。

### CT8：桥过滤的协议族与存储布局对照

`bridgecheck` 与 `rustp2` 使用独立并发组。三项均以原工具链和 CT0 为基础，不混入 Rust 切换、容器命名空间或 SYSVIPC 补丁；另执行模块构建与同源 Binder 检查。

| 配置 | 对照 | 改动 |
|---|---|---|
| ct8f | CT0 | `0004` 仅暴露原无提示的 NETFILTER_FAMILY_BRIDGE 开关，显式置 y，不启用 BRIDGE_NETFILTER |
| ct8fp | ct8f | `0005` 将桥钩子数组从 netns_nf 移到原 netfilter_net_ops 管理的每网络命名空间独立分配区 |
| ct8bp | ct7b | 只用 `0005`，BRIDGE_NETFILTER=y 自动选中协议族，仍不启用 PHYSDEV |

`0005` 使用 pernet 的 id/size 和 net_generic，保留各钩子的 RCU 访问与原注册流程。不复用已有存储、伪造版本或屏蔽字段检查。新 GPL 辅助接口是否进入最终导出表也需比对。检查 net、netns_nf 原字段，另查 skb_ext、net_bridge、br_input_skb_cb、nf_queue_entry；不能因为前两者恢复就认定网桥兼容。仅开启协议族不等于启用桥过滤。还需验证命名空间创建及销毁、并发收发、实际规则及额外访问开销，当前所有实验均不用于刷机。

### 交叉比对与网桥扩展编号（仅本地）

```sh
python3 tools/binder_matrix.py work/full.tsv dist/previous/ct0 dist/current/ct0
python3 tools/bridge_layout.py work/stock.btf dist/current/ct8bp/data/Image
```

前者接收含 `rust_binder.ko` 的本地 TSV 和多个解包后的同源接口清单目录。验证清单、共同源码提交与 tree、各自导入，再按参数顺序交叉比较。输出中模块 0 为本地样本，1 起为各构建样本；状态迁移逐项以第一个内核为参照，区分未解析转为匹配或冲突。不会重命名 Rust 符号。退出成功只表示比较完成，不证明可互换。

后者比较六种结构体的直接布局，并从 BTF 的枚举和数组类型交叉核对 `skb_ext_id` 与 `skb_ext.offset` 长度。即使 `sizeof(skb_ext)` 不变也检查既有编号。发现差异返回 2，信息缺失或歧义报错；不覆盖所有嵌套类型、包处理语义或性能。

### Kleaf Rust 标识复测

`rustkleaf` 和 `rustp2` 使用相同的 p2 工具链、三组内核配置、同源模块检查及独立于网桥的并发通道。新增变量仅为 Android 通用构建规则中固定 crate 标识用的 `RUSTC_FORCE_RUSTC_VERSION=rustc-android`（`kernel/build` 的 `72896261a1612d43fc2fa4c7788fd3ecddbed8d3`，`kleaf/impl/kernel_env.bzl`）。不执行远程构建脚本。实际 rustc 版本必须保持不变，工具链记录额外列出该变量。原厂样本只做本地原名对照，既不改写产出的名称或 CRC，也不按相似名称放行。名称恢复后还要确认是 CRC 匹配还是显式冲突。

### CT9：拆分桥过滤的剩余差异

`bridgefix` 保持 CT8 的编译器，四项均编译模块。普通桥协议族与完整桥过滤不能混为一谈。

| 组别 | 参照 | 唯一新增试验 |
|---|---|---|
| ct9f | ct8fp | `0006` 将 pernet 查询移到独立编译单元，检查原 core.o 所含的五个导出 |
| ct9e | ct8bp | `0007` 让桥扩展编号追加在原扩展之后，不改变原有编号 |
| ct9p | ct9e | `0008` 恢复原 skb_ext.offset 数组长度与 chunks 偏移，桥扩展的偏移单独保存在动态负载前缀中 |
| ct9bp | ct9p | 再加 `0006`，检查与完整桥过滤的组合影响 |

`0008` 只支持此配置，依赖 `0007`。额外使用一个 8 字节元数据块，计入 slab 申请、初始负载位置和写时复制长度，不从原有扩展槽位取空间。实际 slab 档位、热点路径和设备功耗影响未测。仅在 CT9P/CT9BP 对 `tools/bridge_layout.py` 指定 `--prefix`：仍要求原扩展编号 0、桥编号 1、内联数组长度 1、原头部偏移不变，额外的桥扩展依然报告差异。BTF 无法证明动态存储和网络转发的正确性。未修改模块检查、CRC 或早期配置；net_bridge、nf_queue_entry 和桥输入位仍需单独复查。这些构建不用于刷机。

### CT10：合并验证，不用于刷机

`integrate` 使用独立并发通道，三个单项或批次均固定 `rustp2` 和 Kleaf 标识、保留正常模块构建及检查。沿用 `0005` 至 `0008`，不加入 SYSVIPC、PIDS 或 v1 devices。

| 版本 | 主要对照 | 验证目标 |
|---|---|---|
| ct10b | CT9BP / Kleaf CT0 | 只有桥过滤，切换 Rust 环境后检查完整导出能否保持 CT0 水平 |
| ct10i | Kleaf CT7I | 合入 CT9BP 的桥过滤补丁，保留 PID/USER/IPC、POSIX 消息队列及精简 IPVLAN |
| ct10ip | CT10I | 只再启用 xtables PHYSDEV 桥端口匹配 |

`tools/merge_guard.py` 在同源模块检查后，基于公开 CI 产物的规范化 SHA256 检查全部导出（含类别与命名空间）、同源 Binder 导入及网桥字段和编号。若与对应公开对照不一致则失败，仍保留诊断产物供离线分析。网桥参照是 CT9BP **而非原厂**；它与 CT0 的 `br_input_skb_cb`、`net_bridge`、`nf_queue_entry` 直接布局仍有差异。前缀动态数据、实际加载、签名及转发行为不在此检查范围内。与原厂模块的原名匹配仅在本地进行，不上传手机采样。

### ARM64 虚拟机功能复核（仅 GitHub 临时运行器）

手动选择 `guest.yml` 的 `all`、`regression`、`stress`、`services` 或单个对照。仅接受 `vm/source.py` 为每个配置指定的组织仓库、分支（`main` 或 `ct11-regression`）、构建提交和首次运行的成功任务。核对 GitHub 产物摘要、内部清单、源码提交和 tree、Rust 标识、ARM64 4K 头、单独锁定的 Image 摘要及来宾 release。不下载或加载手机模块。产物过期时停止，不会自动换成其他版本、触发重编或发布镜像。

用 QEMU `virt` 的 TCG 模拟启动原始 Image 和临时静态 initramfs，无主机目录映射、外接网卡和虚拟磁盘。仅虚拟机使用 PL011 控制台收集输出，不改变手机内核或外设。测试程序只允许作为指定版本的来宾 PID 1 运行，不要在手机或宿主机直接执行。它不模拟 ColorOS、手机固件、真实驱动、AVB 或 Root。

- CT7I、CT10I、CT10IP 及 CT11 各组的用户和 PID 命名空间、独立 POSIX 消息队列、BinderFS 反复挂载及 OverlayFS 写时复制和 xattr。CT10B 不包含这组功能，不计作通过。
- 各组：挂载 cgroup v2、创建空分组并记录可见控制器；PIDS 专项仅在 CT11 运行，未测 v1 devices。每轮新建网络命名空间与两对 veth，桥接两个独立端点，四轮共 128 次双向 UDP 交付，对比 CT7I 与启用桥过滤配置的 IPv4 FORWARD 计数。CT10IP 另查 PHYSDEV 注册和端口规则命中。
- 结果要求内核版本、逐项标识、每轮计数和关机退出码全部满足预期。编译成功或模拟器退出不能单独算通过。QEMU 耗时不作为真机性能、稳定性或功耗结论。

### CT11：PIDS 存储与运行语义对照（仅云端实验）

手动选择 `pidscheck`。`ct11r` 是 CT7I 上开启原版 `CGROUP_PIDS` 的负对照，预期不兼容厂商模块，**即使工作流成功也不是候选**。`ct11p` 另加 `0009`；`ct11bp` 在 CT10I 之上验证同一补丁，额外运行桥过滤计数。三个版本都不加 SYSVIPC、v1 devices 或 PHYSDEV。

`0009` 保留既有 8 个控制器的编号及 5 个内联数组长度，给 PIDS 真实编号 8、总计 9 项。动态 css_set 的 PIDS 节点跟随同一分配与 RCU 生命周期，初始对象另设静态存储。cgroup 利用本树已有的 `cgroup_kmi_ext_info`（原为 `ANDROID_KABI_DECLONLY` 类型），将控制器状态、销毁计数和链表放在原 freezer 之后；子组按最终释放时机回收，另处理默认及 v1 根对象。没有新加 CRC 排除标记。哈希、比较、迁移、反向迭代和创建销毁都需要验证，不能据静态尺寸断言认定可靠。

同一次构建使用 `tools/pids_guard.py` 对比 CT7I 的 ABI、编号和数组，并在独立 QEMU 来宾中测试真实 v2 层级限制。叶组限额 3、父组限额 1 时应拒绝 fork；父限额增至 2 应成功，并核对两级 `pids.current`、迁移后计数及组删除，重复 8 轮。静态或运行检查失败不互相覆盖；第 13 轮未覆盖 v1 重绑定。后续的短期并发与重绑定测试仍无法覆盖全部调用方、厂商模块、Android 实机或长期压力。严禁将实验镜像作为刷机成品。


### CT11BPX 与第 14 轮回归

`guest.yml` 的 `regression` 复用四个已锁定的旧镜像。运行 [53238708542](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53238708542) 使用提交 `821184c` 的新来宾程序，四组通过。以下计数均来自隔离 QEMU。

| 组别 | PIDS 争用 | FORWARD 计数增量 | 规则类型 | 4 轮合计丢弃 / 收到 |
| --- | --- | ---: | --- | --- |
| CT11BP | 8 轮通过 | 128 | IPv4 地址 | 4 / 4 |
| CT11P | 8 轮通过 | 0 | IPv4 地址，桥流量绕过 | 0 / 8 |
| CT10I | 未配置 | 128 | IPv4 地址 | 4 / 4 |
| CT10IP | 未配置 | 128 | PHYSDEV 桥端口 | 4 / 4 |

每轮先验证 32 个 UDP 包双向交付，再在新建的网络命名空间中插入单向 DROP 规则，轮换源端口。表中最后一列仅统计插入后的两个探测包。PHYSDEV 只按实际进出桥端口和桥转发标志匹配。要求指定方向丢包、反向收到正确内容、规则及默认策略的计数各增加一次。无桥过滤组须双向交付且两个计数均为零。

PIDS 每轮先将两个工作进程迁入限额 1 的同一叶组，核实迁移可以超限。再迁一个进程到兄弟组，解除叶组限制，让两者同时竞争父组剩余的一个名额。成功者的子进程在管道上等待，直到另一方收到 EAGAIN 且核对两叶及父组计数。所有进程退出后，三个计数必须回零并成功删组。同步起跑不保证两个系统调用在内核中实际重叠。

`build.yml` 的单独选项 `ct11bpx` 在 CT11BP 上开启 `CONFIG_NETFILTER_XT_MATCH_PHYSDEV`，另改 release 便于追溯。沿用 CT11 的工具链、补丁序列、布局和导出检查。原 `pidscheck` 三组保持不变。新镜像由构建任务就地测试，不从其他分支下载。

#### PIDS 访问和释放复查

- 对固定社区树 `b34ba95b87be27e889c4e90818ed9b638347f226` 检索五个数组、任务访问器和控制器编号。对应用 0009 的配置，`tools/pids_access.py` 在准备阶段核对树、五份补丁后文件摘要和直接下标清单。代码改动后须重新审阅，不能仅更新摘要。
- cpuset 的两处固定下标为 0，调度器的 CPU 下标为 1。debug.c 两处动态下标只在 CGROUP_DEBUG 启用时编译，此选项须保持关闭。工具目录不参与内核清单。BPF 自测 profiler.inc.h 按控制器总数遍历原数组，perf 工具也有直接取下标的代码，不能假定外部 BPF 程序或厂商模块的旧内联访问兼容。
- 默认根的扩展是静态对象。v1 根与尾部扩展共同分配，建根失败和正常销毁都通过 cgroup_free_root 延迟释放。动态子组在建立链表前分配扩展，创建失败在 out_free_cgrp 回收，成功后在 css_free_rwork_fn 的非根路径释放。动态 css_set 的扩展与主体同一次分配，链接分配失败直接释放，正常路径随主体由 kfree_rcu 回收。
- 第 14 轮静态复查和短时测试未覆盖低内存故障注入、v1/v2 重绑定压力、长期 RCU 回收、IPv6、NAT、签名或手机启动。不得据此刷机。

[CT11BPX 构建 53238905158](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53238905158) 使用提交 `b0cc0e8`。合并配置与 CT11BP 仅差 PHYSDEV 和 release，9,921 项导出和 245 项同源 Binder 导入与 CT7I、CT10IP、CT11BP 相等，来宾争用与四轮桥端口规则检查通过。

### 服务网络对照

手动选择 `services` 并行构建 CT11SET、CT11RECENT、CT11SVC。三者沿用 CT11BPX 的补丁和检查。SET 新增 ipset 四类哈希表和 xt_set，来宾验证四类集合的创建销毁及 hash:ip 的增删、存在和不存在。RECENT 新增 xt_recent，在 PHYSDEV 匹配后记录源地址，核对每个新网络命名空间仅记入预期的一条。SVC 合并这两组。测试不涵盖完整集群、实际用户空间工具或手机网络。

[构建 53241784121](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53241784121) 的三组均通过。与 CT11BPX 相比，源码、工具链和七个补丁一致。9,921 项内核导出（含 CRC、类别和命名空间）以及 245 项同源 Rust Binder 导入均相等。

`tools/service_config.py` 在合并配置后检查 CT11BPX 的 2,378 项赋值。先逐项核对本组新增选项（含整数默认值）和 release，再对其余赋值进行规范化摘要比对。遇到意外差异时，先查看完整 `kernel.config` 差异。这个检查与导出、Binder、BTF 和来宾测试分别判定。

### 第 16 轮复核

[运行 53252146309](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53252146309) 在 GitHub 托管运行器上复用了 11 份锁定镜像，11 组均通过各自的来宾检查。CT11R 保留为负对照。每个 CT11 来宾执行以下检查。

- 8 轮父子层级限额，另做 32 轮并发争用，核对 32 次允许、32 次拒绝、160 次迁移和 32 次清空。执行 4 轮 PIDS v1/v2 重绑定，核对占用拒绝、v1 限额和恢复。
- 验证 cgroup v2 设备策略在子组生效、迁出后恢复访问、解除后重新进入可用。未启用 v1 devices。
- 在独立网络命名空间验证 IPv4 UDP REDIRECT、三段式路由拓扑下的 MASQUERADE 和回包。三个匹配报文转换并恢复，另有三个绕行对照。桥接测试包含双向 IPv6、IPv4 禁止分片时的拒绝和允许分片后的重组。
- 两个 VXLAN 共享同一对 veth 和外层 UDP 端口。每端的两个 VNI 使用相同接收端口，收发两端使用不同端口，避免本机广播副本被读作回包。4 个单播和 4 个广播均交付，在观察窗口内没有跨 VNI 误收。MACVLAN bridge 和 IPVLAN L2 各核对双向 8 个报文，未覆盖 L3S。
- CT11SET 和 CT11SVC 还执行 xt_set 成员增删与逐包计数。6 次探测中 2 次按预期丢弃，4 次交付，删除成员后恢复通行。CT11RECENT 和 CT11SVC 每轮检查端口匹配后记录的源地址。

#### IPVS 和网桥 VLAN 的独立对照

`build.yml` 的 `edge` 在 CT11SVC 基础上并行编译三组。[首次运行 53245848550](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53245848550) 的三组均被静态检查拦截。保留这些组作诊断，不将其加入 `guest.yml` 的镜像白名单。

| 配置 | 内核导出 CRC 变化数 | 观察到的直接布局差异 |
| --- | ---: | --- |
| CT11IPVS | 1,235 | `net` 字段签名变化，大小仍为 4,160 字节 |
| CT11VLAN | 0 | `net_bridge` 从 1,784 增至 1,800 字节，`br_input_skb_cb` 字段签名变化 |
| CT11EDGE | 1,235 | 同时出现上述两类差异 |

IPVS 测试在新网络命名空间先启用回环接口，再创建 TCP、UDP 轮询服务，读回后端并逐项删除。网桥 VLAN 测试检查开关的写入和读回。它们均未覆盖负载均衡吞吐或带标签帧的实际隔离。兼容性检查一旦失败，来宾结果不会使该构建转为通过。

#### SYSVIPC 和 Rust Binder

使用同一次 [Kleaf 对照构建 53144938433](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53144938433) 的两份 Binder 报告运行以下命令。

```sh
python3 tools/sysvipc_delta.py path/to/ct7i/binder path/to/ct7si/binder
```

预期退出码为 2。原名比较发现 2 项移除、2 项新增、23 项共有符号 CRC 变化。两组各有 245 项同源 Binder 导入，双向交叉比对均有 220 项匹配、2 项缺失、23 项冲突。两个 Rust 名称的消歧标记变化涉及 `rb_node` 和 `rb_root`。即使相关 CRC 相等，名称也不能互换。该实验同时改变了 SYSVIPC 和补丁 0002，不能单独归因于其中之一。

#### 最终复核记录

- [CT11SVC 全量重编 53252829843](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53252829843) 使用 `174e3d5`。配置、镜像、同源 Binder、布局和隔离来宾检查均通过。
- [三组重编 53251155227](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53251155227) 使用 `bc47e78`。启用来宾回环接口后，两组 IPVS 的 TCP、UDP 后端增删和读回均通过。三组来宾均通过，三组构建仍因静态差异失败，继续隔离。
- [最终镜像回归 53253013944](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53253013944) 使用 `31ec4d7`。42 项单测通过，11 份锁定镜像合计 132 个来宾测试通过。复用的 CT11SVC 仍来自 53241784121，独立重编没有改动镜像白名单。

### 第 17 轮 · 容器资源限制

[服务网络四组](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53256261776) 使用提交 `014334f` 的测试程序。CT11BPX、CT11SET、CT11RECENT、CT11SVC 全部通过。测试仅在 GitHub 托管的 ARM64 模拟来宾内执行，沿用第 16 轮的镜像摘要。

- 在空的 cgroup v2 子组同时启用 CPU、内存和进程限制。单个子进程使用 4 MiB 匿名页，软阈值 2 MiB、硬上限 16 MiB。检查 `memory.events` 中 `high` 增加、`oom_kill` 为零。没有主动触发内存耗尽。
- 每 20 ms 分配 5 ms CPU 时间，累计至少 75 ms 进程 CPU 时间，再读取 `cpu.stat` 验证实际发生节流。该测试不衡量真机性能或配额精度。
- 等待 `cgroup.events` 确认冻结后发出请求，100 ms 内应无回复。解冻后必须读到正确应答，且进程正常退出、`pids.current` 从 1 回到 0。最后删除子组并撤销本次委派。

[压力对照四组](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53256485108) 的 CT11BP、CT11P、CT11R、CT11BPX 均通过。两轮共 8 个来宾任务，覆盖 7 份不同镜像。CT11BPX 在两轮中重复通过。CT11R 的原厂符号冲突仍在，继续作为负对照。

### 第 18 轮 · 容器根文件系统和可复现的源码补丁

[四组服务网络镜像](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53262291796) 均通过新增的 CT11 根文件系统验证。来宾用 tmpfs 作为初始挂载点，在独立的 PID、挂载、IPC 和网络命名空间中由 PID 1 切换到 OverlayFS，卸载旧根并挂载 proc。删除一个底层文件、删除并重建一个非空目录的内容后，父进程重新以只读方式挂载同一套上下层。验证两处旧内容不可见、底层文件内容均保留、新文件内容可读、写打开返回 EROFS。该实验只覆盖同一次开机内的重挂载。

运行 guest.yml 的 all 或 ct11svc 可取得 PLK110-CT11SVC-source。它将 0001、0003、0005 至 0009 合并为一份补丁，涉及 22 个文件。Git 索引按顺序应用七份补丁与一次应用合并补丁所得的树均为 `08be18dbe063397e3ea7a12c19d1117c242443cc`，反向应用恢复原树。配置片段随包附带，独立于 Git 树校验。与锁定镜像的构建提交 `1dc8bdd` 对照，补丁和两份配置片段均无改动。

[全量复核 53262540425](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53262540425) 使用提交 `fc51bbc`，11 组锁定镜像与源码包任务全部通过。本轮复用了原有内核镜像，仅在云端重新编译测试程序。CT11R 仍是已知有冲突的对照。

### 第 19 轮 · 分区模块依赖

在本机仓库根目录运行以下命令。只读已有 TSV 与内核符号表，第二条另读当前系统的 /proc/modules。不要把实机数据放进 Actions。公开测试仅用合成数据。

```sh
python3 -B -m tools.module_graph work/full.tsv work/providers.tsv dist/vmlinux.symvers --boot-only
python3 -B -m tools.module_graph work/full.tsv work/providers.tsv dist/vmlinux.symvers --live
```

按文件名归一化连字符，以导入和导出的名称、CRC 集合划分变体。相同接口只保留一个代表路径，不能据此断定文件相同。依次选择每组的一个版本，计算每个模块必须先满足的提供方，循环或受阻依赖不会进入已解析集合。任一组合无法全部解析，或实机存在未覆盖模块或边差异，返回 2。没有检查未进入版本表的引用、命名空间、许可证、签名或加载时序。

本次样本中，1,069 条路径归为 702 个模块名，变体列依次代表 zram 和 zsmalloc。vendor_boot 与 vendor_dlkm 中这两组的接口相同。

| CT11SVC 选择 | 静态可解析 | 依赖边 | 与运行中系统一致的边 |
| --- | ---: | ---: | ---: |
| 系统 zram，两种 zsmalloc 分别核验 | 701 / 702 | 1,088 | 1,049 / 1,054 |
| 厂商 zram，两种 zsmalloc 分别核验 | 702 / 702 | 1,093 | 1,054 / 1,054 |

运行中系统有 695 个 Live 模块，其中 5 个在原始全量表之外，故检查仍返回 2。实机依赖来自当前内核，未启动候选镜像。仅取 vendor_boot 时 500 / 506 个模块可解析，60 个名称由其他分区提供。缺失名称涉及 5 个直接依赖者和 1 个间接依赖者。该集合包含可能延后加载的文件，无法由此推断首阶段启动失败。负对照 CT11IPVS 即使与实机边全部吻合，厂商组合也只有 82 / 702 个可解析。

一加公开源码解释了两个差异。以下引用固定在 OnePlus 15 分支的核对提交。

- [zram_opt.c](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8850/blob/4c03af1d6d462b9573a7a9f85b983c6bae49497a/vendor/oplus/kernel/mm/zram_opt/zram_opt.c#L64) 依赖 [hybridswapd.c 导出的 free_zram_is_ok](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8850/blob/4c03af1d6d462b9573a7a9f85b983c6bae49497a/vendor/oplus/kernel/mm/hybridswap_zram/hybridswap/hybridswapd.c#L1236)。样本中的系统 zram 缺少该接口。
- [厂商分支的 zsmalloc.c](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8850/blob/d56830f69fa7cdda22716d65c8a7c89848938cf2/mm/zsmalloc.c#L1210) 另有 zs_map_object_straddle_info。仅靠边集合无法区分两种 zsmalloc。实机两模块的 scmversion 与厂商组一致。
- [官方 common 的 Makefile](https://github.com/OnePlusOSS/android_kernel_common_oneplus_sm8850/blob/4f5102fdbc811bcc0fd952daaa584db66d40c725/Makefile) 对应 6.12.58，KMI 6。三个仓库均无法按实机厂商版本前缀定位到同一提交。本轮保留 6.12.69 基线。

[云端复验 53263764479](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53263764479) 完成 49 项单元测试、CT11SVC 来宾和合并源码补丁复核。

### 第 21 轮 · CT11PRIV 私有 PIDS 扩展

在 CT11TAIL 的配置与网桥路径上增加 `0011`：`cgroup_kmi_ext_info` 只保留原 freezer 内容，PIDS 状态放入内核私有扩展分配；默认根、v1 根和动态 cgroup 各自使用与主体匹配的存储生命周期。原有 PIDS 子系统编号、拆分数组和访问路径不变。

[CT11PRIV 构建 53271514184](https://github.com/zyd291-Lab/plk110-container-gki/actions/runs/53271514184) 完成。`tools/pids_guard.py` 报告 `cgroup_kmi_ext_info` 为原 24 字节 freezer 布局；`cgroup`、`css_set`、`cgroup_root` 与 CT7I 的所查直接布局一致，公开导出及同源 Binder 导入一致，网桥布局匹配 CT11TAIL。隔离 QEMU 中 PIDS 限额、32 轮并发和 4 轮重绑定通过；同一构建的容器根、资源限制、桥队列及网络检查通过。

这是减少一个 KMI 扩展布局差异的云端候选，不代表完整 OEM ABI、原厂模块加载或真机启动兼容。未下载到手机、未刷入、未重启；仍禁止视为可刷镜像。

### 第 22 轮 · CT11FIT 桥过滤与一加调度接口

`build.yml` 选择 `ct11fit`，从 CT11PRIV 保留 0011，以 0012 替代 0010，不叠加两份桥存储补丁。两条网桥创建路径（ioctl、rtnetlink）均分配 1784 字节的私有对象，首成员仍是 1480 字节的 net_bridge。MTU、初始化和路由查询使用同一份尾部存储。NFQUEUE 保留 88 字节的头，路由键紧随其后，物理端口引用在键之后对齐放置，`entry->size` 覆盖整个对象供分段复制。未启用 ebtables 和 nftables 时不引入 broute 标志。只适用于锁定的配置与源码；这不是对任意外部网桥分配器的兼容承诺。

参考社区实现时区分芯片和调度路径：

- [cctv18 的 SM8750 移植](https://github.com/cctv18/oppo_oplus_realme_sm8750/tree/1f68e2c058416a79dcdc5f5052000d8b7d3e7d36) 和 [Lunar Scheduling Extension](https://github.com/Lunation-Studio/lunarkernel_sched_extention/tree/fcc60f7afa092132078a43c59b101d12916fc340) 有助于区分调度、负载跟踪、影子计时器和调频。不能用 6.6 的 scx 或 Slim WALT 实现代替 SM8850 的原厂调度扩展。
- [SM8850 对应工作流](https://github.com/cctv18/oppo_oplus_realme_sm8850/blob/bde7443b6c00b20c8867b57809f612b197d54646/.github/workflows/fastbuild_6.12.69_gki.yml#L468-L489) 提示 PID 命名空间与 Midas、sched_assist 有交互风险。保留真实 PID 查找语义和原厂模块代码，不使用占位任务或运行时二进制改写。其问题是否影响精确固件尚未实证。[同版本 CPH2747 项目](https://github.com/Unnidentified/op15-gki-kernel/tree/35a287bc6996a486a50b9892495d0af9ab53b6a0) 的设备和用户空间不同，不直接照搬其调度和编译参数。
- [OnePlusOSS SM8850 模块入口](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8850/blob/4c03af1d6d462b9573a7a9f85b983c6bae49497a/vendor/oplus/kernel/cpu/sched_ext/main.c#L31-L51) 依赖设备树、BPF kfunc、HMBird II 和场景管理。[调度钩子](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8850/blob/4c03af1d6d462b9573a7a9f85b983c6bae49497a/vendor/oplus/kernel/cpu/sched_ext/hmbird_II/hmbird_II.c#L507-L516) 和 [调频器](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8850/blob/4c03af1d6d462b9573a7a9f85b983c6bae49497a/vendor/oplus/kernel/cpu/sched_ext/hmbird_II/hmbird_II_freqgov.c#L921-L940) 由厂商模块提供。`tools.fit.check_sched` 核对 common 侧的 10 项配置和 12 个导出名称。只保留接口，不重复注册调度器，不切换 governor，不覆盖温控或游戏服务策略。

`tools.embedded` 的 CT11FIT 检查另含 14 个 SCX、CPUFreq、CPU idle 与调度结构。只核对按值嵌套的形状，不跟踪指针目标或验证回调行为。ARM64 来宾中的 cpu-clamp 测试通过迁移单个工作进程读取实际 uclamp 上下限，不能代替厂商游戏服务、帧率或功耗测量。手机的模块、BTF 和本地比较报告一律不上传。

### CT11FRAME · 帧负载下限实验（不自动启用）

`build.yml` 的 `ct11frame` 在 CT11FIT 上单独加入 0013，参考 [SM8850 get_frame_vutil](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8850/blob/4c03af1d6d462b9573a7a9f85b983c6bae49497a/vendor/oplus/kernel/cpu/sched/frame_boost/frame_info.c#L470-L529) 的默认余量曲线。仅 cgroup v2 的 cpu.uclamp.min 增加写入格式 `frame FPS ELAPSED_US BUFFERS`，FPS 为 30–165，帧内已用时间为 0–1000000 微秒，按整毫秒计算。缓冲数 0/1 使用较短时限，2 使用整帧时限，3 及以上请求下限 0。沿用原有权限、层级上限和读回格式，不改变 v1、普通百分比和 max 写入语义。

仅用于隔离实验的专用渲染组。请求和常规 uclamp 设置一样保持到下一次写入，调用方必须在帧结束或退出时恢复原值；未挂接游戏进程或系统服务，不自动识别帧、不替换 HMBird II。来宾检查同一工作进程的有效下限、上限约束和普通写入恢复；不代表游戏帧率或功耗表现。

### CT11GKI · Android cpuctl 与帧实际负载

按 [构建说明](BUILD-PLK110.md) 复现。0014 只用于本配置，在 0013 之后应用。两版 CT11GKI 请以配方提交、`inputs.txt` 中的 0014 和 Image 摘要区分，不要只看 `uname -r`。

Android 可把 CPU 控制器挂在 v1 `/dev/cpuctl`，同时在 v2 使用 memory。v1 和 v2 非根组共用原有 `cpu.uclamp.min` 写入权限与锁；仅解析显式 `frame FPS ELAPSED_US BUFFERS [RUNTIME_US]` 请求，不改变控制器挂载、原有百分比、`max` 或根组行为。只应由独占管理专用渲染组的调用方使用，不要操作共享的 top-app 组。

- 前三项沿用 CT11FRAME。可选第四项是自帧起点以来单个渲染线程实际消耗的 CPU 微秒数，不能超过帧内已用时间。参考 [SM8850 get_frame_putil()](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8850/blob/4c03af1d6d462b9573a7a9f85b983c6bae49497a/vendor/oplus/kernel/cpu/sched/frame_boost/frame_info.c#L537-L554) 的 FRAME_ZONE 分支，以纳秒计算 `floor(runtime_ns * 1024 / floor(1e9 / FPS))`。本移植取虚拟和实际负载的较大值，饱和到 1024，仍服从组上限。缓冲数 ≥ 3 时请求 0。没有真实 CPU 样本时省略第四项，不用墙钟时间冒充 CPU 时间。
- `vm/init.c` 的 `android-frame-v1` 在无盘来宾单独挂载 v1 CPU，检查 60/120/165 FPS 输入、错误拒绝、上限、缓冲和原生调度接管恢复。v2 保留原有迁移、场景恢复与容器回归。FPS 是测试输入，不是实测结果。
- `tools/frame_scene.h` 是调用侧示例，不是 ColorOS 服务。请求持续到下次写入，调用者必须在帧结束、退出、样本超时或原生接管时恢复；没有自动检测或崩溃回收。没有替换原生 HMBird II、改动频率表或关闭温控。

### R28 · ColorOS 只读观测和 R27 镜像联动回放

`python3 -B -m tools.coloros_scene --samples 50` 在 Android 本机只读采样约 5 秒，输出分类计数，不上传，不记录 PID、进程名、原始时间戳或帧组内容。读取 game_pid、进程启动时间、v1 cpu 组、帧组、两簇 governor、SCX、HMBird II、CFBT 和 [frame_sync](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8850/blob/4c03af1d6d462b9573a7a9f85b983c6bae49497a/vendor/oplus/kernel/cpu/game_opt/frame_sync.c)。CFBT 开关开启即保守让路，不等同于已证实它在调度游戏。`event_changes` 只表示稀疏采样间看到的变化，不能当 FPS。即使 `candidate` 也不会写手机调度参数。

`guest.yml` 的 `ct11gki` 固定到 R27 成功提交、归档和镜像摘要。用同一 Python 解析器处理合成节点及独立渲染器样本，`vm/coloros.py` 生成意图序列，仅由无盘 QEMU 的 PID 1 来宾测试写专用组。检查 8 条退出路径、一次 poll 超时恢复和真实有效 uclamp。手机端没有渲染器时钟输入、写回服务、超时守护或自动接管。`tools.kernel_identity` 对照来宾 Linux notes 与已校验 Image，提取 GNU build ID，供后续区分相同 release 的构建；不是安全启动证明。

### CT11OKI · 高通双窗口和分阶段下限（0015）

`build.yml` 选 `ct11oki`。在 CT11GKI 的 11 份补丁之后叠加 0015；不影响 `ct11gki` 对照。参考一加 SM8850 固定版本 [frame_group.c](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8850/blob/4c03af1d6d462b9573a7a9f85b983c6bae49497a/vendor/oplus/kernel/cpu/sched/frame_boost/frame_group.c#L1463-L1547)、[frame_timer.c](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8850/blob/4c03af1d6d462b9573a7a9f85b983c6bae49497a/vendor/oplus/kernel/cpu/sched/frame_boost/frame_timer.c) 和同目录 frame_info.c。复用非根组 `cpu.uclamp.min`，新增请求 `frame-qcom FPS ELAPSED_US BUFFERS RUNTIME_US PREV_US STEP STEP_US`，不是手机执行指令。没有改变现有百分比、max 或 frame 格式。

- 上一帧与本帧的单线程 CPU 微秒数用相同帧率归一化，物理负载取较大值。单缓冲下遇到负载回落或上一帧低于 100 时抑制虚拟负载；双缓冲还要求当前低于虚拟值的一半。缓冲数 ≥3 只保留物理负载。不同于原厂按频率和组缩放的累计量，调用方必须按帧提供数据，刷新率、渲染线程或游戏变化时必须重置历史。
- `input` 3 ms、`animation` 和 `traversal` 4 ms 达到后请求至少 400；输入和动画在半帧阈值后请求至少 500。阈值按原厂整数毫秒取半。非活动阶段和预动画必须传 `none 0`。阶段下限不用于三缓冲或更多；层级上限仍生效。只处理收到样本时的状态，不在内核注册计时器或直接操作调频器。
- 本实验仅用于独占的渲染组。写入值保持到下次更新；过期或异常样本被拒绝但不会撤销上次写入。调用者须结束时恢复原值，不能把缺失样本当成 0，不可对共享 top-app 组写入。原厂接管时不应叠加。R28 观测器仍只读。来宾 256 轮是短时调度回归，不证明长期稳定性、游戏性能或功耗。
