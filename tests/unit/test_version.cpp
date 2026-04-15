#include <gtest/gtest.h>
#include "panja/version.hpp"

namespace panja::test {

TEST(VersionTest, ReturnsNonEmptyString)
{
    const auto ver = panja::version();
    EXPECT_FALSE(ver.empty());
}

TEST(VersionTest, MatchesProjectVersion)
{
    const auto ver = panja::version();
    EXPECT_EQ(ver, "0.1.0");
}

}  // namespace panja::test
