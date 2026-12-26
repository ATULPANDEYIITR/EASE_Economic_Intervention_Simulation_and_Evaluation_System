cmake_minimum_required(VERSION 3.20)

project(EASE_Economic_Intervention_Simulation_and_Evaluation_System
       VERSION 2.2.0
       DESCRIPTION "Economic intervention simulation and evaluation reference engine"
       LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_executable(ease_cli main.cpp)
target_compile_options(ease_cli PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang>:-Wall;-Wextra;-Wpedantic;-Werror>
    $<$<CXX_COMPILER_ID:MSVC>:/W4;/WX>
)

include(CTest)
if(BUILD_TESTING)
    add_test(NAME ease_cpp_self_test COMMAND ease_cli --self-test)
endif()

install(TARGETS ease_cli RUNTIME DESTINATION bin)
