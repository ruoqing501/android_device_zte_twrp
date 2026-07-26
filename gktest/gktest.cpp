#include <aidl/android/hardware/gatekeeper/IGatekeeper.h>
#include <android/binder_manager.h>
#include <cstdio>
#include <vector>

using aidl::android::hardware::gatekeeper::GatekeeperEnrollResponse;
using aidl::android::hardware::gatekeeper::GatekeeperVerifyResponse;
using aidl::android::hardware::gatekeeper::IGatekeeper;

int main() {
    const char* name = "android.hardware.gatekeeper.IGatekeeper/default";
    printf("isDeclared=%d\n", AServiceManager_isDeclared(name) ? 1 : 0);
    ndk::SpAIBinder binder(AServiceManager_waitForService(name));
    auto gk = IGatekeeper::fromBinder(binder);
    if (!gk) { printf("FAIL: no service\n"); return 1; }

    int32_t uid = 999999;
    std::vector<uint8_t> pwd = {'t','e','s','t','1','2','3','4'};

    GatekeeperEnrollResponse ersp;
    auto st = gk->enroll(uid, std::nullopt, std::nullopt, pwd, &ersp);
    printf("enroll: isOk=%d statusCode=%d handleLen=%zu reenroll=%d\n",
           st.isOk() ? 1 : 0, ersp.statusCode,
           ersp.enrolledPasswordHandle.has_value() ? ersp.enrolledPasswordHandle->size() : 0,
           ersp.statusCode);
    if (!ersp.enrolledPasswordHandle.has_value()) { printf("FAIL: no handle\n"); return 1; }

    GatekeeperVerifyResponse vrsp;
    st = gk->verify(uid, 0, *ersp.enrolledPasswordHandle, pwd, &vrsp);
    printf("verify: isOk=%d statusCode=%d timeoutMs=%d token_mac_len=%zu challenge=%lld userId=%lld authId=%lld authType=%d\n",
           st.isOk() ? 1 : 0, vrsp.statusCode, vrsp.timeoutMs,
           vrsp.hardwareAuthToken.mac.size(),
           (long long)vrsp.hardwareAuthToken.challenge,
           (long long)vrsp.hardwareAuthToken.userId,
           (long long)vrsp.hardwareAuthToken.authenticatorId,
           (int)vrsp.hardwareAuthToken.authenticatorType);
    return 0;
}
