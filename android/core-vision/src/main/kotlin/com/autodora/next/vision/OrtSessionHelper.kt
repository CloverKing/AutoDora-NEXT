package com.autodora.next.vision

import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import java.io.File
import java.io.FileInputStream
import java.nio.ByteBuffer
import java.nio.channels.FileChannel

/**
 * Shared ONNX Runtime (`1.32.0`) pure-FP32 session builder for Phase 4 V3-XL:
 *  - Uses ONNX Runtime's native 4-thread ARM64 NEON / ASIMD `CPUExecutionProvider` (`MLAS` + `NCHWc`
 *    graph optimizations). NOTE: Do NOT attach `addXnnpack(...)` on `onnxruntime-android:1.32.0` —
 *    its XNNPACK EP passes `channels = (size_t)-1` (`stride = -4`) into `xnn_f32_rmax_ukernel` on
 *    symbolic/dynamic-axis `Softmax` nodes (`BoardMasterGridNetV3-XL` & `PP-OCRv5` SVTR), causing an
 *    immediate `SIGSEGV (SEGV_ACCERR)` at Scudo secondary-allocator guard pages on ARM64 Android 15/16!
 *  - Disables spin-waiting (`session.intra_op.allow_spinning = "0"`) to prevent thermal throttling
 *    between battle frames, and disables `memoryPatternOptimization` on dynamic-shape sessions.
 *  - Maps uncompressed `.onnx` APK assets (`noCompress += listOf("onnx")`) via OS `mmap`
 *    ([MappedByteBuffer]) with **0 bytes of Java `byte[]` heap allocation**, avoiding Android
 *    heap OOMs even on 95MB+ server-grade models.
 */
internal data class MappedOrtSession(
    val session: OrtSession,
    val mappedBufferRef: ByteBuffer?
) {
    fun close() {
        runCatching { session.close() }
    }
}

internal object OrtSessionHelper {

    const val DEFAULT_ORT_THREADS = 4

    fun createFp32SessionOptions(
        numThreads: Int = DEFAULT_ORT_THREADS,
        dynamicShapes: Boolean = true
    ): OrtSession.SessionOptions {
        val threads = numThreads.coerceIn(1, 8)
        return OrtSession.SessionOptions().apply {
            setIntraOpNumThreads(threads)
            setInterOpNumThreads(1)
            setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT)
            if (dynamicShapes) {
                setMemoryPatternOptimization(false)
            }
            runCatching { addConfigEntry("session.intra_op.allow_spinning", "0") }
        }
    }

    fun openAssetSessionZeroCopy(
        context: Context,
        ortEnv: OrtEnvironment,
        assetPath: String,
        numThreads: Int = DEFAULT_ORT_THREADS,
        dynamicShapes: Boolean = true
    ): MappedOrtSession {
        createFp32SessionOptions(numThreads = numThreads, dynamicShapes = dynamicShapes).use { opts ->
            val mapped = runCatching {
                context.assets.openFd(assetPath).use { afd ->
                    FileInputStream(afd.fileDescriptor).use { fis ->
                        fis.channel.map(FileChannel.MapMode.READ_ONLY, afd.startOffset, afd.length)
                    }
                }
            }.getOrNull()

            if (mapped != null) {
                val sess = ortEnv.createSession(mapped, opts)
                return MappedOrtSession(session = sess, mappedBufferRef = mapped)
            }

            // Fallback if an asset was packaged compressed in a custom debug/test build:
            // stream once to `noBackupFilesDir` so native C++ ORT loads from path without Java byte[] OOM.
            val cacheFile = File(context.noBackupFilesDir, "ort_cache_${assetPath.replace('/', '_')}")
            if (!cacheFile.exists() || cacheFile.length() == 0L) {
                context.assets.open(assetPath).use { inp ->
                    cacheFile.outputStream().use { out -> inp.copyTo(out, bufferSize = 64 * 1024) }
                }
            }
            val sess = ortEnv.createSession(cacheFile.absolutePath, opts)
            return MappedOrtSession(session = sess, mappedBufferRef = null)
        }
    }

    fun openFileSession(
        ortEnv: OrtEnvironment,
        modelFile: File,
        numThreads: Int = DEFAULT_ORT_THREADS,
        dynamicShapes: Boolean = true
    ): MappedOrtSession {
        createFp32SessionOptions(numThreads = numThreads, dynamicShapes = dynamicShapes).use { opts ->
            val sess = ortEnv.createSession(modelFile.absolutePath, opts)
            return MappedOrtSession(session = sess, mappedBufferRef = null)
        }
    }
}
