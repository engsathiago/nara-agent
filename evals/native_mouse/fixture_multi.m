#import <Cocoa/Cocoa.h>
#import <unistd.h>

@interface MultiFixture : NSObject <NSApplicationDelegate>
@property (strong) NSWindow *window;
@property (strong) NSTextField *input;
@end

@implementation MultiFixture
- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    NSDictionary *env = NSProcessInfo.processInfo.environment;
    NSString *title = env[@"NARA_FIXTURE_TITLE"];
    NSString *buttonTitle = env[@"NARA_FIXTURE_BUTTON"];
    NSInteger x = [env[@"NARA_FIXTURE_X"] integerValue];
    NSInteger fieldX = [env[@"NARA_FIXTURE_FIELD_X"] integerValue];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
    self.window = [[NSWindow alloc] initWithContentRect:NSMakeRect(x, 180, 400, 240)
                                             styleMask:(NSWindowStyleMaskTitled | NSWindowStyleMaskClosable)
                                               backing:NSBackingStoreBuffered defer:NO];
    self.window.title = title;
    NSTextField *label = [NSTextField labelWithString:@"Enter a phrase, then choose this window's button"];
    label.frame = NSMakeRect(30, 155, 350, 24);
    [self.window.contentView addSubview:label];
    self.input = [[NSTextField alloc] initWithFrame:NSMakeRect(fieldX, 110, 300, 30)];
    self.input.identifier = @"fixture-input";
    [self.window.contentView addSubview:self.input];
    NSButton *button = [NSButton buttonWithTitle:buttonTitle target:self action:@selector(record:)];
    button.frame = NSMakeRect(fieldX, 55, 120, 34);
    [self.window.contentView addSubview:button];
    [self.window makeKeyAndOrderFront:nil];
    [[NSString stringWithFormat:@"%d\n", getpid()] writeToFile:env[@"NARA_FIXTURE_READY"]
                                                atomically:YES encoding:NSUTF8StringEncoding error:nil];
}
- (void)record:(id)sender {
    NSDictionary *env = NSProcessInfo.processInfo.environment;
    NSDictionary *result = @{ @"run_id": env[@"NARA_FIXTURE_RUN_ID"] ?: @"unset",
                              @"window": env[@"NARA_FIXTURE_TITLE"] ?: @"unset",
                              @"text": self.input.stringValue ?: @"" };
    NSData *data = [NSJSONSerialization dataWithJSONObject:result options:NSJSONWritingSortedKeys error:nil];
    [data writeToFile:env[@"NARA_FIXTURE_OUT"] atomically:YES];
}
@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSApplication *app = [NSApplication sharedApplication];
        MultiFixture *delegate = [MultiFixture new];
        app.delegate = delegate;
        [app run];
    }
    return 0;
}
