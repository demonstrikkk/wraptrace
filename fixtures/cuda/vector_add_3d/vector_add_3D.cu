#include <cuda_runtime.h>

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>

#define N 1000000
#define BLOCK_1D 256
#define BLOCK_3D_X 8
#define BLOCK_3D_Y 8
#define BLOCK_3D_Z 4

__global__ void vector_add_1d(const float *a, const float *b, float *c, int n) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) {
        c[i] = a[i] + b[i];
    }
}

__global__ void vector_add_3d(
    const float *a,
    const float *b,
    float *c,
    int nx,
    int ny,
    int nz
) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    int j = blockIdx.y * blockDim.y + threadIdx.y;
    int k = blockIdx.z * blockDim.z + threadIdx.z;
    if (i < nx && j < ny && k < nz) {
        int idx = i + j * nx + k * nx * ny;
        c[idx] = a[idx] + b[idx];
    }
}

static double now_seconds() {
    using clock = std::chrono::steady_clock;
    auto point = clock::now().time_since_epoch();
    return std::chrono::duration<double>(point).count();
}

static void init_vector(float *values, int n) {
    for (int i = 0; i < n; ++i) {
        values[i] = static_cast<float>(rand()) / static_cast<float>(RAND_MAX);
    }
}

static bool check(const float *expected, const float *actual, int n) {
    for (int i = 0; i < n; ++i) {
        if (std::fabs(expected[i] - actual[i]) > 1e-4f) {
            return false;
        }
    }
    return true;
}

int main() {
    const size_t size = static_cast<size_t>(N) * sizeof(float);
    float *h_a = static_cast<float *>(malloc(size));
    float *h_b = static_cast<float *>(malloc(size));
    float *h_cpu = static_cast<float *>(malloc(size));
    float *h_gpu_1d = static_cast<float *>(malloc(size));
    float *h_gpu_3d = static_cast<float *>(malloc(size));

    srand(7);
    init_vector(h_a, N);
    init_vector(h_b, N);
    for (int i = 0; i < N; ++i) {
        h_cpu[i] = h_a[i] + h_b[i];
    }

    float *d_a = nullptr;
    float *d_b = nullptr;
    float *d_1d = nullptr;
    float *d_3d = nullptr;
    cudaMalloc(&d_a, size);
    cudaMalloc(&d_b, size);
    cudaMalloc(&d_1d, size);
    cudaMalloc(&d_3d, size);
    cudaMemcpy(d_a, h_a, size, cudaMemcpyHostToDevice);
    cudaMemcpy(d_b, h_b, size, cudaMemcpyHostToDevice);

    const int nx = 100;
    const int ny = 100;
    const int nz = 100;
    const dim3 block_3d(BLOCK_3D_X, BLOCK_3D_Y, BLOCK_3D_Z);
    const dim3 grid_3d(
        (nx + block_3d.x - 1) / block_3d.x,
        (ny + block_3d.y - 1) / block_3d.y,
        (nz + block_3d.z - 1) / block_3d.z
    );
    const int grid_1d = (N + BLOCK_1D - 1) / BLOCK_1D;

    double cpu_total = 0.0;
    double one_d_total = 0.0;
    double three_d_total = 0.0;

    for (int i = 0; i < 5; ++i) {
        double start = now_seconds();
        for (int j = 0; j < N; ++j) {
            h_cpu[j] = h_a[j] + h_b[j];
        }
        cpu_total += now_seconds() - start;

        cudaMemset(d_1d, 0, size);
        start = now_seconds();
        vector_add_1d<<<grid_1d, BLOCK_1D>>>(d_a, d_b, d_1d, N);
        cudaDeviceSynchronize();
        one_d_total += now_seconds() - start;

        cudaMemset(d_3d, 0, size);
        start = now_seconds();
        vector_add_3d<<<grid_3d, block_3d>>>(d_a, d_b, d_3d, nx, ny, nz);
        cudaDeviceSynchronize();
        three_d_total += now_seconds() - start;
    }

    cudaMemcpy(h_gpu_1d, d_1d, size, cudaMemcpyDeviceToHost);
    cudaMemcpy(h_gpu_3d, d_3d, size, cudaMemcpyDeviceToHost);
    bool correct_1d = check(h_cpu, h_gpu_1d, N);
    bool correct_3d = check(h_cpu, h_gpu_3d, N);

    double cpu_ms = cpu_total * 1000.0 / 5.0;
    double one_d_ms = one_d_total * 1000.0 / 5.0;
    double three_d_ms = three_d_total * 1000.0 / 5.0;

    printf("1D Results are %s\n", correct_1d ? "correct" : "incorrect");
    printf("3D Results are %s\n", correct_3d ? "correct" : "incorrect");
    printf("CPU average time: %.6f milliseconds\n", cpu_ms);
    printf("GPU 1D average time: %.6f milliseconds\n", one_d_ms);
    printf("GPU 3D average time: %.6f milliseconds\n", three_d_ms);
    printf("Speedup (CPU vs GPU 1D): %.6fx\n", cpu_ms / one_d_ms);
    printf("Speedup (CPU vs GPU 3D): %.6fx\n", cpu_ms / three_d_ms);

    cudaFree(d_a);
    cudaFree(d_b);
    cudaFree(d_1d);
    cudaFree(d_3d);
    free(h_a);
    free(h_b);
    free(h_cpu);
    free(h_gpu_1d);
    free(h_gpu_3d);
    return (correct_1d && correct_3d) ? 0 : 1;
}
