// ABOUTME: Reads this process's CPU time and memory footprint, the two numbers the bench reports per phase.
// ABOUTME: CPU time is user plus system from getrusage; footprint is task_vm_info's phys_footprint, as Xcode shows it.
import Darwin
import Foundation

public enum ProcessMeter {
    /// User plus system CPU seconds this process has used so far.
    public static func cpuSeconds() -> Double {
        var usage = rusage()
        precondition(getrusage(RUSAGE_SELF, &usage) == 0, "getrusage failed: \(errno)")
        func seconds(_ time: timeval) -> Double { Double(time.tv_sec) + Double(time.tv_usec) / 1_000_000 }
        return seconds(usage.ru_utime) + seconds(usage.ru_stime)
    }

    /// The memory footprint in bytes.
    public static func footprintBytes() -> UInt64 {
        var info = task_vm_info_data_t()
        var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<integer_t>.size)
        let result = withUnsafeMutablePointer(to: &info) { pointer in
            pointer.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
                task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count)
            }
        }
        precondition(result == KERN_SUCCESS, "task_info failed: \(result)")
        return info.phys_footprint
    }
}
