"""
FMEA 并发处理引擎
等价于 Java FmeaPipelineService 中的 8-thread ExecutorService
"""
import asyncio
import logging
from typing import List, Callable, Awaitable, TypeVar, Optional

logger = logging.getLogger(__name__)

T = TypeVar("T")

# 默认并发数
DEFAULT_CONCURRENCY = 8


class ConcurrentFmeaEngine:
    """FMEA 并发处理引擎

    使用 asyncio.Semaphore 控制并发数，等价于 Java 的 ExecutorService(8 threads)
    """

    def __init__(self, concurrency: int = DEFAULT_CONCURRENCY):
        self.concurrency = concurrency
        self.semaphore = asyncio.Semaphore(concurrency)

    async def process_batch(
        self,
        items: list,
        processor: Callable[[any], Awaitable[T]],
        on_error: Optional[Callable[[any, Exception], Optional[T]]] = None,
    ) -> list:
        """
        并发处理一批项目

        Args:
            items: 待处理项目列表
            processor: 异步处理函数，接收单个项目，返回结果
            on_error: 错误处理函数，接收(项目, 异常)，返回Optional[结果]

        Returns:
            结果列表（保持与输入顺序一致）
        """

        async def wrapped(item, index: int):
            async with self.semaphore:
                try:
                    result = await processor(item)
                    return index, result, None
                except Exception as e:
                    logger.error(f"Concurrent processing failed for item[{index}]: {e}")
                    if on_error:
                        try:
                            fallback = on_error(item, e)
                            return index, fallback, e
                        except Exception:
                            return index, None, e
                    return index, None, e

        # 并发执行
        tasks = [wrapped(item, i) for i, item in enumerate(items)]
        results_raw = await asyncio.gather(*tasks, return_exceptions=False)

        # 按原始索引排序
        results_raw.sort(key=lambda x: x[0])

        results = []
        for idx, result, error in results_raw:
            if result is not None:
                results.append(result)
            elif error:
                logger.warning(f"Skipping failed item[{idx}]: {error}")

        return results

    async def process_with_progress(
        self,
        items: list,
        processor: Callable[[any], Awaitable[T]],
        progress_callback: Optional[Callable[[int, int], Awaitable[None]]] = None,
        on_error: Optional[Callable[[any, Exception], Optional[T]]] = None,
    ) -> list:
        """
        带进度回调的并发处理

        Args:
            items: 待处理项目列表
            processor: 异步处理函数
            progress_callback: 进度回调 (completed, total)
            on_error: 错误处理函数

        Returns:
            结果列表
        """
        total = len(items)
        completed = 0
        lock = asyncio.Lock()

        async def wrapped(item, index: int):
            nonlocal completed
            async with self.semaphore:
                try:
                    result = await processor(item)
                except Exception as e:
                    logger.error(f"Processing failed for item[{index}]: {e}")
                    if on_error:
                        try:
                            result = on_error(item, e)
                        except Exception:
                            result = None
                    else:
                        result = None

                async with lock:
                    completed += 1
                    if progress_callback:
                        await progress_callback(completed, total)

                return index, result

        tasks = [wrapped(item, i) for i, item in enumerate(items)]
        results_raw = await asyncio.gather(*tasks)

        results_raw.sort(key=lambda x: x[0])
        return [r for _, r in results_raw if r is not None]


# 全局单例
_default_engine: Optional[ConcurrentFmeaEngine] = None


def get_concurrent_engine(concurrency: int = DEFAULT_CONCURRENCY) -> ConcurrentFmeaEngine:
    global _default_engine
    if _default_engine is None:
        _default_engine = ConcurrentFmeaEngine(concurrency)
    return _default_engine
