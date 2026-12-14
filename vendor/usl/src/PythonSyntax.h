#pragma once
#include <string>
namespace usl::detail {
std::string normalizePython(const std::string& source, const std::string& file, bool allowDeprecatedSyntax);
}
