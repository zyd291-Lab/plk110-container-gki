# PLK110 CT11SVC 源码差异包

仅供源码复核。没有启动镜像、厂商驱动、签名密钥或刷写程序。请在工作站或云端的独立空目录使用。基线为 Android 16、6.12.69、KMI 6、ARM64 4 KiB。先通过可信渠道核对来源和摘要，包内校验值只能发现文件损坏。

在解压目录运行以下命令。需要 Bash 和 Git，下载完整的浅层内核源码需要数 GB 空间。

~~~bash
set -eu
sha256sum -c SHA256SUMS
rev=$(sed -n 's/^rev=//p' source.txt)
tree=$(sed -n 's/^tree=//p' source.txt)
patched=$(sed -n 's/^patched=//p' source.txt)
mkdir common
git init -q common
git -C common fetch --depth=1 --no-tags https://github.com/cctv18/android_gki_kernel_common.git "$rev"
test "$(git -C common rev-parse 'FETCH_HEAD^{tree}')" = "$tree"
git -C common checkout --detach "$rev"
git -C common apply --index --whitespace=error "$PWD/ct11svc.patch"
test "$(git -C common write-tree)" = "$patched"
~~~

inputs.txt 记录原始七份补丁的摘要。source.txt 中的 recipe 指向 zyd291-Lab/plk110-container-gki 的构建脚本提交。两份配置片段独立于源码树，顺序为 gki.fragment、ct11svc.fragment。完整编译使用原仓库的 ct11svc 工作流，它会自行应用原始补丁，不要在已打补丁的目录重复应用。源码树一致性不证明实机能启动。
