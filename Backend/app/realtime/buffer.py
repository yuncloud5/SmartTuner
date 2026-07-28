"""
音频滑动窗口缓存模块
====================
提供固定长度的环形缓冲区（Ring Buffer），用于实时音频流场景。

核心功能：
- 固定长度环形缓冲区，自动丢弃旧数据
- 线程安全的写入与读取
- 支持实时滑动窗口分析

典型使用场景：
实时调音时，声卡以 blocksize（如 512 / 1024）为单位持续写入音频，
而音高检测算法需要较长的分析窗口（如 2048 / 4096 samples）。
AudioBuffer 负责将零散的 block 拼接成完整的分析窗口。

设计参数示例：
- 采样率   : 44100 Hz
- 窗口大小 : 2048 ~ 4096 samples
- hop 大小 : 512 samples

依赖：numpy, threading
"""

from __future__ import annotations

import threading

import numpy as np


class AudioBuffer:
    """
    线程安全的环形音频缓冲区。

    内部使用 numpy 预分配数组 + 写指针实现环形写入，
    读取时按写指针回退 ``max_size`` 个采样点获取当前窗口。

    Parameters
    ----------
    max_size : int
        缓冲区最大容量（采样帧数），必须 > 0。
        建议设置为分析窗口长度的 1~2 倍。
    channels : int
        声道数，默认 1（单声道）。

    Raises
    ------
    ValueError
        当 ``max_size`` <= 0 或 ``channels`` <= 0 时抛出。

    Examples
    --------
    >>> buf = AudioBuffer(max_size=4096)
    >>> chunk = np.random.randn(512).astype(np.float32)
    >>> buf.write(chunk)
    >>> window = buf.read()
    >>> window.shape
    (512,)
    """

    def __init__(self, max_size: int, channels: int = 1) -> None:
        if max_size <= 0:
            raise ValueError(f"max_size 必须为正整数，当前值: {max_size}")
        if channels <= 0:
            raise ValueError(f"channels 必须为正整数，当前值: {channels}")

        self._max_size: int = max_size
        self._channels: int = channels
        self._lock: threading.Lock = threading.Lock()

        # 预分配环形缓冲区
        if channels == 1:
            self._buffer: np.ndarray = np.zeros(max_size, dtype=np.float32)
        else:
            self._buffer = np.zeros((max_size, channels), dtype=np.float32)

        # 写入位置指针（环形）
        self._write_pos: int = 0
        # 已写入的总采样数（用于判断是否填满）
        self._total_written: int = 0

    # ------------------------------------------------------------------
    # 属性
    # ------------------------------------------------------------------

    @property
    def max_size(self) -> int:
        """缓冲区最大容量（采样帧数）。"""
        return self._max_size

    @property
    def channels(self) -> int:
        """声道数。"""
        return self._channels

    @property
    def filled(self) -> bool:
        """缓冲区是否已至少填满一次。"""
        with self._lock:
            return self._total_written >= self._max_size

    @property
    def available(self) -> int:
        """当前可读的采样帧数（不超过 max_size）。"""
        with self._lock:
            return min(self._total_written, self._max_size)

    # ------------------------------------------------------------------
    # 核心接口
    # ------------------------------------------------------------------

    def write(self, audio: np.ndarray) -> None:
        """
        将音频数据写入缓冲区（环形追加）。

        当写入数据超出缓冲区容量时，自动覆盖最旧的数据。
        支持一维 [frames] 和二维 [frames, channels] 输入。

        Parameters
        ----------
        audio : np.ndarray
            待写入的音频数据，dtype 应为 float32。
            shape 为 [frames]（单声道一维）或 [frames, channels]（多维）。

        Raises
        ------
        TypeError
            当输入不是 numpy.ndarray 时抛出。
        ValueError
            当声道数与缓冲区配置不匹配时抛出。
        """
        if not isinstance(audio, np.ndarray):
            raise TypeError(
                f"audio 必须为 numpy.ndarray，当前类型: {type(audio).__name__}"
            )

        # 统一为 [frames, channels] 格式
        audio_2d = self._to_2d(audio)
        frames = audio_2d.shape[0]

        if frames == 0:
            return

        with self._lock:
            # 单声道缓冲区：展平为 1D 后批量写入
            if self._channels == 1:
                flat = audio_2d.ravel()
                self._write_flat(flat, frames)
            else:
                self._write_frames(audio_2d, frames)
            self._total_written += frames

    def read(self) -> np.ndarray:
        """
        读取当前缓冲区中的所有可用数据（按时间顺序）。

        返回的数据长度等于 ``min(total_written, max_size)``，
        即尚未填满时返回已写入部分，填满后返回完整窗口。

        Returns
        -------
        np.ndarray
            当前缓冲区内容，dtype=float32。
            shape 为 [available]（单声道）或 [available, channels]（多声道）。

        Notes
        -----
        返回的是数据的**副本**，修改不会影响缓冲区内部状态。
        """
        with self._lock:
            n = min(self._total_written, self._max_size)

            if n == 0:
                if self._channels == 1:
                    return np.array([], dtype=np.float32)
                return np.empty((0, self._channels), dtype=np.float32)

            if n < self._max_size:
                # 尚未绕回，数据在 [0, n) 区间
                data = self._buffer[:n].copy()
            else:
                # 已绕回：从 write_pos 开始取 max_size 个样本
                wp = self._write_pos
                if wp == 0:
                    # 恰好写满整圈
                    data = self._buffer.copy()
                else:
                    # 拼接两段：[wp, max_size) + [0, wp)
                    data = np.concatenate(
                        [self._buffer[wp:], self._buffer[:wp]], axis=0
                    )

            return data

    def read_window(self, window_size: int) -> np.ndarray:
        """
        读取最近 ``window_size`` 个采样帧（滑动窗口）。

        如果可用数据不足 ``window_size``，则返回全部可用数据。

        Parameters
        ----------
        window_size : int
            期望的窗口长度（采样帧数），必须 > 0。

        Returns
        -------
        np.ndarray
            最近 ``window_size`` 帧的音频数据副本，dtype=float32。

        Raises
        ------
        ValueError
            当 ``window_size`` <= 0 时抛出。
        """
        if window_size <= 0:
            raise ValueError(f"window_size 必须为正整数，当前值: {window_size}")

        data = self.read()
        if data.shape[0] <= window_size:
            return data
        return data[-window_size:]

    def reset(self) -> None:
        """清空缓冲区，重置写指针和计数器。"""
        with self._lock:
            self._buffer[:] = 0.0
            self._write_pos = 0
            self._total_written = 0

    # ------------------------------------------------------------------
    # 内部方法
    # ------------------------------------------------------------------

    def _write_flat(self, flat: np.ndarray, frames: int) -> None:
        """
        将一维数据批量写入环形缓冲区（单声道专用）。

        Parameters
        ----------
        flat : np.ndarray
            展平后的音频数据，shape=[frames]。
        frames : int
            写入帧数。
        """
        if frames >= self._max_size:
            # 数据量超过缓冲区容量，仅保留最后 max_size 个采样
            self._buffer[:] = flat[-self._max_size:]
            self._write_pos = 0
        else:
            wp = self._write_pos
            end = wp + frames

            if end <= self._max_size:
                # 不跨越边界
                self._buffer[wp:end] = flat
            else:
                # 跨越边界：分两段写入
                first = self._max_size - wp
                self._buffer[wp:] = flat[:first]
                self._buffer[:frames - first] = flat[first:]

            self._write_pos = end % self._max_size

    def _write_frames(self, audio_2d: np.ndarray, frames: int) -> None:
        """
        将二维数据批量写入环形缓冲区（多声道专用）。

        Parameters
        ----------
        audio_2d : np.ndarray
            二维音频数据，shape=[frames, channels]。
        frames : int
            写入帧数。
        """
        if frames >= self._max_size:
            self._buffer[:] = audio_2d[-self._max_size:]
            self._write_pos = 0
        else:
            wp = self._write_pos
            end = wp + frames

            if end <= self._max_size:
                self._buffer[wp:end] = audio_2d
            else:
                first = self._max_size - wp
                self._buffer[wp:] = audio_2d[:first]
                self._buffer[:frames - first] = audio_2d[first:]

            self._write_pos = end % self._max_size

    def _to_2d(self, audio: np.ndarray) -> np.ndarray:
        """
        将输入统一为 [frames, channels] 二维格式。

        Parameters
        ----------
        audio : np.ndarray
            一维 [frames] 或二维 [frames, channels] 音频数据。

        Returns
        -------
        np.ndarray
            二维音频数据，shape=[frames, channels]。

        Raises
        ------
        ValueError
            当声道数与缓冲区配置不匹配时抛出。
        """
        if audio.ndim == 1:
            if self._channels != 1:
                raise ValueError(
                    f"一维音频数据仅适用于单声道缓冲区，"
                    f"当前缓冲区 channels={self._channels}"
                )
            return audio.reshape(-1, 1).astype(np.float32)
        elif audio.ndim == 2:
            if audio.shape[1] != self._channels:
                raise ValueError(
                    f"声道数不匹配：输入 channels={audio.shape[1]}，"
                    f"缓冲区 channels={self._channels}"
                )
            return audio.astype(np.float32)
        else:
            raise ValueError(
                f"音频数据维度不支持：ndim={audio.ndim}，"
                "仅支持一维 [frames] 或二维 [frames, channels] 数组。"
            )

    def __repr__(self) -> str:
        return (
            f"AudioBuffer(max_size={self._max_size}, "
            f"channels={self._channels}, "
            f"available={self.available})"
        )
