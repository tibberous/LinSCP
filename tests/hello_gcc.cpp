#include <iostream>
#include <string>
#include <vector>

int main() {
    std::vector<std::string> words = {"LinSCP", "GCC", "works"};
    for (const auto& word : words) {
        std::cout << word << ' ';
    }
    std::cout << "coffee" << std::endl;
    return 0;
}
