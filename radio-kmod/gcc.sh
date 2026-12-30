#!/bin/bash
if [[ $1 == -print-file-name=include ]];then echo "$R/tool/usr/lib/gcc-cross/aarch64-linux-gnu/12/include";exit 0;fi
exec aarch64-linux-gnu-gcc "$@"
