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
 *  - Activates ARM64 NEON / Oryon 4-thread `XNNPACKExecutionProvider` (`vfmaq_f32` fused kernels)
 *    with seamless fallback to 4-thread CPU EP if XNNPACK is unavailable on a host/emulator.
 *  - Disables spin-waiting (`session.intra_op.allow_spinning = "0"`) to prevent thermal throttling
 *    between battle frames, and disables `memoryPatternOptimization` on dynamic-shape sessions.
 *  - Maps uncompressed `.onnx` APK assets (`noCompress += listOf("onnx")`) via OS `mmap`
 *    ([MappedByteBuffer]) with **0 bytes of Java `byte[]` heap allocation**, avoiding Android
 *    heap OOMs even on 80MB+ server-grade models.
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

    const val DEFAULT_XNNPACK_THREADS = 4

    fun createXnnpackFp32Options(
        numThreads: Int = DEFAULT_XNNPACK_THREADS,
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
            runCatching {
                addXnnpack(mapOf("intra_op_num_threads" to threads.toString()))
            }
        }
    }

    fun openAssetSessionZeroCopy(
        context: Context,
        ortEnv: OrtEnvironment,
        assetPath: String,
        numThreads: Int = DEFAULT_XNNPACK_THREADS,
        dynamicShapes: Boolean = true
    ): MappedOrtSession {
        createXnnpackFp32Options(numThreads = numThreads, dynamicShapes = dynamicShapes).use { opts ->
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
        numThreads: Int = DEFAULT_XNNPACK_THREADS,
        dynamicShapes: Boolean = true
    ): MappedOrtSession {
        createXnnpackFp32Options(numThreads = numThreads, dynamicShapes = dynamicShapes).use { opts ->
            val sess = ortEnv.createSession(modelFile.absolutePath, opts)
            return MappedOrtSession(session = sess, mappedBufferRef = null)
        }
    }
}
