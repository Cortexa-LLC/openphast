#pragma once

#include <string_view>

namespace panja {

/// Returns the human-readable version string, e.g. "0.1.0".
std::string_view Version() noexcept;

}  // namespace panja
