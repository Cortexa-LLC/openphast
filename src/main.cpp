#include <cstdlib>
#include <iostream>

#include "panja/version.hpp"

int main()
{
    std::cout << "panja-bridge v" << panja::version() << "\n";
    return EXIT_SUCCESS;
}
