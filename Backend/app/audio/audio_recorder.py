"""
音频采集模块
============
通过系统麦克风采集实时音频数据，并将其转换为可供后续处理的
numpy.ndarray PCM 格式数字信号。

职责边界：仅负责音频采集，不包含任何音频分析或音高检测逻辑。

依赖：sounddevice, numpy
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import sounddevice as sd


class AudioRecorder:
    """
    麦克风音频采集器。

    使用 sounddevice（PortAudio 封装）从系统默认输入设备采集音频，
    返回 numpy.ndarray 格式的 PCM 浮点数据（dtype=float32，范围 [-1.0, 1.0]）。

    Parameters
    ----------
    sample_rate : int
        采样率（Hz），默认 16000。常见取值：8000 / 16000 / 22050 / 44100 / 48000。
    channels : int
        声道数量，默认 1（单声道）。立体声设为 2。
    device : int or str or None
        指定输入设备 ID 或名称。为 None 时使用系统默认麦克风。
        可通过 ``sd.query_devices()`` 查看可用设备列表。

    Examples
    --------
    >>> recorder = AudioRecorder(sample_rate=44100)
    >>> audio = recorder.record(duration=3.0)
    >>> audio.shape
    (132300, 1)
    >>> audio.dtype
    dtype('float32')
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        device: Optional[int | str] = None,
    ) -> None:
        self.sample_rate: int = sample_rate
        self.channels: int = channels
        self.device: Optional[int | str] = device

    # ------------------------------------------------------------------
    # 公开接口
    # ------------------------------------------------------------------

    def record(self, duration: float) -> np.ndarray:
        """
        录制指定时长的音频并返回 PCM 数据。

        Parameters
        ----------
        duration : float
            录音时长，单位为秒，必须 > 0。

        Returns
        -------
        np.ndarray
            shape = (int(sample_rate * duration), channels)，
            dtype = float32，值域 [-1.0, 1.0]。

        Raises
        ------
        ValueError
            当 duration <= 0 时抛出。
        RuntimeError
            当底层音频设备打开失败时抛出。
        """
        if duration <= 0:
            raise ValueError(f"录音时长必须大于 0，当前值: {duration}")

        frames = int(self.sample_rate * duration)

        try:
            audio: np.ndarray = sd.rec(
                frames=frames,
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="float32",
                device=self.device,
                blocking=True,
            )
        except sd.PortAudioError as exc:
            raise RuntimeError(
                f"音频设备打开失败（device={self.device!r}）: {exc}"
            ) from exc

        return audio

    def record_to_buffer(
        self,
        duration: float,
        out: np.ndarray,
    ) -> np.ndarray:
        """
        录制音频并写入预先分配的 numpy 缓冲区（减少内存分配开销）。

        Parameters
        ----------
        duration : float
            录音时长（秒），必须 > 0。
        out : np.ndarray
            预先分配的缓冲区，shape 须为 (frames, channels)，dtype 须为 float32。

        Returns
        -------
        np.ndarray
            与 ``out`` 相同引用，填充完毕后的音频数据。

        Raises
        ------
        ValueError
            当 ``out`` 的 shape 与期望不匹配时抛出。
        """
        if duration <= 0:
            raise ValueError(f"录音时长必须大于 0，当前值: {duration}")

        expected_frames = int(self.sample_rate * duration)
        if out.shape != (expected_frames, self.channels):
            raise ValueError(
                f"缓冲区 shape 不匹配：期望 {(expected_frames, self.channels)}，"
                f"实际 {out.shape}"
            )

        sd.rec(
            frames=expected_frames,
            samplerate=self.sample_rate,
            channels=self.channels,
            dtype="float32",
            device=self.device,
            blocking=True,
            out=out,
        )
        return out

    # ------------------------------------------------------------------
    # 流式采集接口（用于未来实时音频流场景）
    # ------------------------------------------------------------------

    def stream(
        self,
        blocksize: int = 1024,
        callback: Optional[sd.InputStreamCallback] = None,
    ) -> sd.InputStream:
        """
        创建一个非阻塞的音频输入流，适用于实时连续采集场景。

        调用方需自行管理流的生命周期（``stream.start()`` / ``stream.stop()``）。

        Parameters
        ----------
        blocksize : int
            每次回调传递的帧数，默认 1024。
        callback : callable or None
            符合 sounddevice.InputStreamCallback 签名的回调函数。
            若为 None，则创建一个默认回调（仅丢弃数据）。

        Returns
        -------
        sd.InputStream
            已配置完毕但尚未启动的输入流对象。
        """
        if callback is None:

            def callback(  # type: ignore[misc]
                indata: np.ndarray,
                frames: int,
                time_info: object,
                status: sd.CallbackFlags,
            ) -> None:
                pass  # 默认静默丢弃

        return sd.InputStream(
            samplerate=self.sample_rate,
            channels=self.channels,
            dtype="float32",
            blocksize=blocksize,
            device=self.device,
            callback=callback,
        )

    # ------------------------------------------------------------------
    # 工具方法
    # ------------------------------------------------------------------

    @staticmethod
    def list_devices() -> str:
        """
        返回系统中所有可用音频设备的描述字符串。

        Returns
        -------
        str
            设备列表，可直接 print 查看。
        """
        return str(sd.query_devices())

    def __repr__(self) -> str:
        return (
            f"AudioRecorder(sample_rate={self.sample_rate}, "
            f"channels={self.channels}, device={self.device!r})"
        )
